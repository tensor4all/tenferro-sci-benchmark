// The non-template part of the C++ harness (include/harness.hpp): the command line, files, JSON
// and SHA-256. Mirrors src/harness/src/lib.rs (run_command, main).
#include "harness.hpp"

#include <charconv>
#include <cstdio>
#include <ctime>
#include <fstream>
#include <iostream>
#include <iterator>
#include <map>
#include <sstream>

namespace harness {

uint64_t now_ns() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<uint64_t>(ts.tv_sec) * 1000000000ull + static_cast<uint64_t>(ts.tv_nsec);
}

long need_order(std::optional<long> o) {
    if (!o) throw UsageError("this function needs --order");
    return *o;
}

void no_order(std::optional<long> o) {
    if (o) throw UsageError("this function takes no --order");
}

// ---- SHA-256 (FIPS 180-4), checked by the tests against Python's hashlib ----
namespace {
const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

inline uint32_t rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }

void block(uint32_t h[8], const uint8_t *p) {
    uint32_t w[64];
    for (int i = 0; i < 16; i++)
        w[i] = (uint32_t(p[4 * i]) << 24) | (uint32_t(p[4 * i + 1]) << 16) | (uint32_t(p[4 * i + 2]) << 8) |
               uint32_t(p[4 * i + 3]);
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        uint32_t ch = (e & f) ^ (~e & g);
        uint32_t t1 = hh + S1 + ch + K[i] + w[i];
        uint32_t S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        uint32_t mj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = S0 + mj;
        hh = g;
        g = f;
        f = e;
        e = d + t1;
        d = c;
        c = b;
        b = a;
        a = t1 + t2;
    }
    h[0] += a;
    h[1] += b;
    h[2] += c;
    h[3] += d;
    h[4] += e;
    h[5] += f;
    h[6] += g;
    h[7] += hh;
}
} // namespace

std::string sha256_hex(const void *data, size_t len) {
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    const uint8_t *p = static_cast<const uint8_t *>(data);
    size_t full = len / 64;
    for (size_t i = 0; i < full; i++) block(h, p + 64 * i);
    uint8_t tail[128] = {0};
    size_t rem = len - 64 * full;
    std::memcpy(tail, p + 64 * full, rem);
    tail[rem] = 0x80;
    size_t tl = rem + 1 + 8 <= 64 ? 64 : 128;
    uint64_t bitlen = static_cast<uint64_t>(len) * 8;
    for (int i = 0; i < 8; i++) tail[tl - 1 - i] = static_cast<uint8_t>(bitlen >> (8 * i));
    for (size_t off = 0; off < tl; off += 64) block(h, tail + off);
    static const char *hex = "0123456789abcdef";
    std::string s;
    for (int i = 0; i < 8; i++)
        for (int j = 3; j >= 0; j--) {
            uint8_t b = static_cast<uint8_t>(h[i] >> (8 * j));
            s += hex[b >> 4];
            s += hex[b & 15];
        }
    return s;
}

namespace {

// The little-endian byte image of the values (x86-64 is little-endian).
static_assert(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__, "the data files are little-endian");

std::vector<double> read_words(const std::string &path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) throw UsageError(path + ": cannot open");
    std::vector<char> b((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    if (b.size() % 8 != 0)
        throw UsageError(path + ": " + std::to_string(b.size()) + " bytes is not a whole number of f64");
    std::vector<double> w(b.size() / 8);
    std::memcpy(w.data(), b.data(), b.size());
    return w;
}

void write_bytes(const std::string &path, const void *data, size_t len) {
    std::FILE *f = std::fopen(path.c_str(), "wb");
    if (!f) throw UsageError(path + ": cannot create");
    if (len && std::fwrite(data, 1, len, f) != len) {
        std::fclose(f);
        throw UsageError(path + ": write failed");
    }
    if (std::fclose(f) != 0) throw UsageError(path + ": close failed");
}

// Shortest round-trip decimal, as Rust's `{:?}` for f64 (a JSON number for finite values).
std::string num(double x) {
    char buf[64];
    auto r = std::to_chars(buf, buf + sizeof buf, x);
    std::string s(buf, r.ptr);
    if (s.find_first_of(".en") == std::string::npos) s += ".0";
    return s;
}

std::string json_f64s(const std::vector<double> &v) {
    std::string s = "[";
    for (size_t i = 0; i < v.size(); i++) s += (i ? "," : "") + num(v[i]);
    return s + "]";
}

std::map<std::string, std::string> parse_args(const std::vector<std::string> &a) {
    std::map<std::string, std::string> m;
    for (size_t i = 0; i < a.size(); i += 2) {
        if (a[i].rfind("--", 0) != 0) throw UsageError("unexpected argument " + a[i]);
        std::string k = a[i].substr(2);
        if (i + 1 >= a.size()) throw UsageError("--" + k + " needs a value");
        m[k] = a[i + 1];
    }
    return m;
}

const std::string &get(const std::map<std::string, std::string> &m, const std::string &k) {
    auto it = m.find(k);
    if (it == m.end()) throw UsageError("missing --" + k);
    return it->second;
}

double get_double(const std::map<std::string, std::string> &m, const std::string &k, double def) {
    auto it = m.find(k);
    if (it == m.end()) return def;
    const std::string &s = it->second;
    char *end = nullptr;
    double v = std::strtod(s.c_str(), &end);
    if (s.empty() || *end) throw UsageError("bad --" + k + " " + s);
    return v;
}

long long get_int(const std::string &k, const std::string &s) {
    long long v = 0;
    auto r = std::from_chars(s.data(), s.data() + s.size(), v);
    if (r.ec != std::errc() || r.ptr != s.data() + s.size()) throw UsageError("bad --" + k + " " + s);
    return v;
}

std::string trim_one_line(const char *s) {
    std::string t(s);
    size_t b = t.find_first_not_of(" \t\r\n"), e = t.find_last_not_of(" \t\r\n");
    t = b == std::string::npos ? std::string() : t.substr(b, e - b + 1);
    for (char &c : t)
        if (c == '\n') c = ' ';
    return t + "\n";
}

const char *b(bool v) { return v ? "true" : "false"; }

} // namespace

std::string run_command(const Arm &arm, const std::vector<std::string> &args) {
    if (args.empty()) throw UsageError("usage: <arm> info|list|eval|time ...");
    const std::string &cmd = args[0];
    auto rest = parse_args(std::vector<std::string>(args.begin() + 1, args.end()));
    if (cmd == "info") return trim_one_line(arm.info_json);
    if (cmd == "list") {
        std::string s;
        for (const Entry &e : arm.entries)
            s += "{\"function\":\"" + e.function + "\",\"type\":\"" + e.type + "\",\"derived\":" + b(e.derived) +
                 ",\"order\":" + b(e.has_order) + ",\"arity\":" + std::to_string(e.arity) +
                 ",\"status\":" + b(e.status) + "}\n";
        return s;
    }
    if (cmd != "eval" && cmd != "time") throw UsageError("unknown command " + cmd);
    const std::string &function = get(rest, "function");
    const std::string &ty = get(rest, "type");
    const Entry *entry = nullptr;
    for (const Entry &e : arm.entries)
        if (e.function == function && e.type == ty) {
            entry = &e;
            break;
        }
    if (!entry) throw UsageError("not provided: " + function + " " + ty);
    std::optional<long> order;
    if (rest.count("order")) order = static_cast<long>(get_int("order", rest["order"]));
    const std::string &input = get(rest, "input");
    std::vector<double> words = read_words(input);
    const size_t scalar_words = ty == "df64" ? 2 : 1;
    const size_t input_words = scalar_words * entry->arity;
    if (words.size() % input_words != 0)
        throw UsageError(input + ": words do not contain a whole number of " + std::to_string(entry->arity) +
                         "-argument " + ty + " points");
    if (cmd == "eval") {
        const std::string &output = get(rest, "output");
        EvalResult r = entry->eval(order, words);
        write_bytes(output, r.outputs.data(), r.outputs.size() * 8);
        if (entry->status || r.exceptions > 0) write_bytes(output + ".status", r.status.data(), r.status.size());
        if (r.exceptions > 0)
            std::cerr << "eval: " << r.exceptions
                      << " input(s) threw a C++ exception in the library, written as NaN with status 1. First: "
                      << r.first_exception << "\n";
        return "";
    }
    // time
    TimeOpts opts;
    const std::string &mode = get(rest, "mode");
    if (mode == "throughput")
        opts.mode = Mode::Throughput;
    else if (mode == "latency")
        opts.mode = Mode::Latency;
    else
        throw UsageError("bad --mode " + mode);
    opts.mask = 0;
    if (rest.count("latency-mask-for-test")) {
        std::string s = rest["latency-mask-for-test"];
        if (s.rfind("0x", 0) == 0) s = s.substr(2);
        uint64_t v = 0;
        auto r = std::from_chars(s.data(), s.data() + s.size(), v, 16);
        if (s.empty() || r.ec != std::errc() || r.ptr != s.data() + s.size())
            throw UsageError("bad --latency-mask-for-test " + rest["latency-mask-for-test"]);
        opts.mask = v;
    }
    opts.prime_ms = get_double(rest, "prime-ms", 500.0);
    opts.reps = rest.count("reps") ? static_cast<size_t>(get_int("reps", rest["reps"])) : 15;
    opts.min_rep_ms = get_double(rest, "min-rep-ms", 200.0);
    TimeResult r = entry->time(order, words, opts);
    std::string h = sha256_hex(r.outputs.data(), r.outputs.size() * 8);
    std::ostringstream o;
    o << "{\"function\":\"" << function << "\",\"type\":\"" << ty << "\",\"order\":"
      << (order ? std::to_string(*order) : std::string("null")) << ",\"mode\":\""
      << (opts.mode == Mode::Throughput ? "throughput" : "latency") << "\",\"points\":" << r.points
      << ",\"ns_per_call\":" << json_f64s(r.ns_per_call) << ",\"rep_ms\":" << json_f64s(r.rep_ms)
      << ",\"calls_per_rep\":" << r.calls_per_rep << ",\"passes_per_rep\":" << r.passes_per_rep
      << ",\"prime_ms_actual\":" << num(r.prime_ms_actual) << ",\"prime_passes\":" << r.prime_passes
      << ",\"latency_mask_nonzero\":" << b(opts.mask != 0) << ",\"status_errors_last_pass\":"
      << r.status_errors_last_pass << ",\"outputs_sha256\":\"" << h << "\"}\n";
    return o.str();
}

int run_main(const Arm &arm, int argc, char **argv) {
    std::vector<std::string> args(argv + 1, argv + argc);
    try {
        std::string s = run_command(arm, args);
        std::fwrite(s.data(), 1, s.size(), stdout);
        std::fflush(stdout);
        return 0;
    } catch (const std::exception &e) {
        std::fprintf(stderr, "error: %s\n", e.what());
        return 2;
    }
}

} // namespace harness
