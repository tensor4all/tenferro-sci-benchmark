# Writes scripts/julia/<arm>/build-info.json for a Julia arm (called by scripts/julia/julia-harness/scripts/common.sh,
# build_julia_arm, in the arm's environment and with the run flags). The record, from environment
# variables and from this process: ARM, MODULE, LIBRARY, VERSION_STR, LICENCE, LIB_PACKAGES (the
# library packages, loaded here so that their shared libraries can be hashed), EXTRA_JSON (an
# object merged in, as raw JSON text), JULIA_FLAGS_STR, JULIA_HOME, ROOT.
#
# Recorded: Julia's version, commit, LLVM and versioninfo(); the binaries' SHA-256 (julia,
# libjulia, libjulia-internal, the system image); the run flags and the CPU the JIT targets; every
# package of the Manifest with its version, git tree hash and licence file; the shared libraries
# that the library packages load (path and SHA-256); the SHA-256 of Project.toml, Manifest.toml
# and the Julia sources of the arm and the harness; the campaign commit.
using Pkg, SHA, Libdl, InteractiveUtils

const ROOT = ENV["ROOT"]
const ARM = ENV["ARM"]
const ARM_DIR = joinpath(ROOT, "scripts", "julia", ARM)

sha(path) = bytes2hex(open(sha256, path))
run_(cmd) = strip(read(cmd, String))

# ---- a small JSON writer (no JSON package in the arm environments) ----
struct RawJSON
    s::String
end
jstr(s::AbstractString) = "\"" * escape_string(s) * "\""
tojson(x::RawJSON, ind) = x.s
tojson(x::AbstractString, ind) = jstr(x)
tojson(x::Bool, ind) = x ? "true" : "false"
tojson(x::Integer, ind) = string(x)
tojson(x::Nothing, ind) = "null"
function tojson(x::AbstractVector, ind)
    isempty(x) && return "[]"
    p = " "^(ind + 1)
    return "[\n" * join([p * tojson(v, ind + 1) for v in x], ",\n") * "\n" * " "^ind * "]"
end
function tojson(x::AbstractVector{<:Pair}, ind)
    isempty(x) && return "{}"
    p = " "^(ind + 1)
    return "{\n" * join([p * jstr(string(k)) * ": " * tojson(v, ind + 1) for (k, v) in x], ",\n") * "\n" * " "^ind * "}"
end

const LIBS_BEFORE = Set(Libdl.dllist())
for p in split(ENV["LIB_PACKAGES"])
    @eval import $(Symbol(p))
end

jhome = ENV["JULIA_HOME"]
binaries = Pair{String,Any}[]
for rel in ("bin/julia", "lib/libjulia.so.$(VERSION)", "lib/julia/libjulia-internal.so.$(VERSION)",
            "lib/julia/libjulia-codegen.so.$(VERSION)", "lib/julia/sys.so")
    f = joinpath(jhome, rel)
    isfile(f) && push!(binaries, rel => sha(f))
end

deps = Any[]
for (uuid, d) in sort(collect(Pkg.dependencies()); by = kv -> kv[2].name)
    lic = nothing
    if d.source !== nothing && isdir(d.source)
        for cand in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "LICENCE.md")
            f = joinpath(d.source, cand)
            if isfile(f)
                lic = Pair{String,Any}["file" => cand, "first_line" => strip(first(eachline(f))), "sha256" => sha(f)]
                break
            end
        end
    end
    push!(deps, Pair{String,Any}[
        "name" => d.name, "uuid" => string(uuid),
        "version" => d.version === nothing ? nothing : string(d.version),
        "tree_hash" => d.tree_hash === nothing ? nothing : string(d.tree_hash),
        "is_direct_dep" => d.is_direct_dep,
        "source" => d.is_tracking_path ? relpath(d.source, ROOT) : (d.tree_hash === nothing ? "stdlib (the Julia installation)" : "registry General"),
        "licence_file" => lic,
    ])
end

# The shared libraries the library packages load (JLL artifacts), and OpenLibm and the Fortran
# runtime, which Julia itself loads before them. Package images are identified by the Manifest.
libs = Any[]
for l in sort(Libdl.dllist())
    occursin("/compiled/", l) && continue
    if !(l in LIBS_BEFORE) || occursin(r"libopenlibm|libgfortran|libquadmath", l)
        f = realpath(l)
        push!(libs, Pair{String,Any}["path" => replace(l, ROOT * "/" => ""), "realpath_sha256" => sha(f)])
    end
end

sources = Pair{String,Any}[]
for f in vcat([joinpath("scripts", "julia", ARM, "Project.toml"), joinpath("scripts", "julia", ARM, "Manifest.toml")],
              [joinpath("scripts", "julia", ARM, "src", s) for s in readdir(joinpath(ARM_DIR, "src"))],
              [joinpath("scripts", "julia", "julia-harness", "Project.toml"), joinpath("scripts", "julia", "julia-harness", "src", "BenchHarness.jl")])
    push!(sources, f => sha(joinpath(ROOT, f)))
end

vi = sprint(versioninfo)
dirty = !isempty(run_(`git -C $ROOT status --porcelain --untracked-files=no`))
flags = ENV["JULIA_FLAGS_STR"]
info = Pair{String,Any}[
    "arm" => ARM,
    "library" => ENV["LIBRARY"],
    "version" => ENV["VERSION_STR"],
    "licence" => ENV["LICENCE"],
    "language" => "Julia",
    "compiler" => "Julia $(VERSION) (commit $(Base.GIT_VERSION_INFO.commit_short)), LLVM $(Base.libllvm_version), JIT for $(Sys.CPU_NAME)",
    "flags" => "$(joinpath(jhome, "bin", "julia")) $flags --project=scripts/julia/$ARM -e 'using $(ENV["MODULE"]); exit($(ENV["MODULE"]).main(ARGS))'",
    "julia" => Pair{String,Any}[
        "version" => string(VERSION),
        "commit" => Base.GIT_VERSION_INFO.commit,
        "home" => jhome,
        "binaries_sha256" => binaries,
        "versioninfo" => vi,
        "cpu_name" => Sys.CPU_NAME,
        "cpu_target" => Base.JLOptions().cpu_target == C_NULL ? "default" : unsafe_string(Base.JLOptions().cpu_target),
        "opt_level" => Int(Base.JLOptions().opt_level),
        "check_bounds" => Int(Base.JLOptions().check_bounds),
        "threads" => Threads.nthreads(),
        "interactive_threads" => Threads.nthreads(:interactive),
        "gc_threads" => Threads.ngcthreads(),
        "depot" => "extern/deps/julia-depot (gitignored) : $(joinpath(jhome, "share", "julia"))",
        "load_path" => "@:@stdlib",
        "env" => "OPENBLAS_NUM_THREADS=1 JULIA_PKG_OFFLINE=true JULIA_PKG_PRECOMPILE_AUTO=0",
        "note" => "default compilation (protocol §6): the JIT and the package images target the host CPU ($(Sys.CPU_NAME)), so muladd may become an FMA; the Rust and C/C++ arms are built for generic x86-64",
    ],
    "deps" => deps,
    "shared_libraries" => libs,
    "sources_sha256" => sources,
    "campaign" => Pair{String,Any}["commit" => run_(`git -C $ROOT rev-parse HEAD`), "dirty" => dirty],
    "harness" => "scripts/julia/julia-harness",
    "extra" => RawJSON(ENV["EXTRA_JSON"]),
]
text = tojson(info, 0) * "\n"
write(joinpath(ARM_DIR, "build-info.json"), text)
println("wrote scripts/julia/$ARM/build-info.json")
