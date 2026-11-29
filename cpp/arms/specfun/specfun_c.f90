! C-interoperable wrappers around the primary entries of W. J. Cody's SPECFUN (ACM TOMS 715),
! for the `specfun` arm (main.cpp). Each wrapper takes its argument by value and calls the
! documented function subprogram (BESJ0, ..., EONE); the packets' CALxxx routines are "intended
! for internal packet use only" (TOMS 715 headers), so they are not called directly. The
! wrapped units are extracted from the pinned 715.gz with their double-precision lines enabled
! (build.sh).
module specfun_c
  use iso_c_binding, only: c_double
  implicit none
  double precision, external :: besj0, besy0, besj1, besy1, besi0, besei0, besi1, besei1, &
                                besk0, besek0, besk1, besek1, ei, eone
contains
  real(c_double) function specfun_besj0(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besj0 = besj0(a)
  end function
  real(c_double) function specfun_besy0(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besy0 = besy0(a)
  end function
  real(c_double) function specfun_besj1(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besj1 = besj1(a)
  end function
  real(c_double) function specfun_besy1(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besy1 = besy1(a)
  end function
  real(c_double) function specfun_besi0(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besi0 = besi0(a)
  end function
  real(c_double) function specfun_besei0(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besei0 = besei0(a)
  end function
  real(c_double) function specfun_besi1(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besi1 = besi1(a)
  end function
  real(c_double) function specfun_besei1(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besei1 = besei1(a)
  end function
  real(c_double) function specfun_besk0(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besk0 = besk0(a)
  end function
  real(c_double) function specfun_besek0(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besek0 = besek0(a)
  end function
  real(c_double) function specfun_besk1(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besk1 = besk1(a)
  end function
  real(c_double) function specfun_besek1(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_besek1 = besek1(a)
  end function
  real(c_double) function specfun_ei(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_ei = ei(a)
  end function
  real(c_double) function specfun_eone(x) bind(c)
    real(c_double), value :: x
    double precision :: a
    a = x
    specfun_eone = eone(a)
  end function
end module specfun_c
