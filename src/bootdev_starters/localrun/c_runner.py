"""Local runner for C lessons, including the injected munit harness."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from ..languages import Language, c_command, source_file, version_of
from .common import (
    CheckResult,
    RunOutcome,
    combined_output,
    lesson_copy,
    run_process,
)

# Boot.dev C lessons target C11-style code, but some courses now use the
# C23 ``nullptr`` keyword. ``-std=gnu11`` keeps GNU extensions working and
# ``-Dnullptr=NULL`` makes ``nullptr`` usable on older compilers too; the
# munit header repeats the definition for test lessons. ``-include stddef.h``
# guarantees ``NULL``/``size_t`` exist even in translation units that do not
# include any standard header themselves (for example exercise.c files that
# only include exercise.h).
C_FLAGS = ["-std=gnu11", "-O0", "-Dnullptr=NULL", "-include", "stddef.h"]

MUNIT_HEADER = r"""#ifndef BOOTDEV_MUNIT_H
#define BOOTDEV_MUNIT_H

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if defined(__STDC_VERSION__) && __STDC_VERSION__ < 202311L
#ifndef nullptr
#define nullptr NULL
#endif
#endif

#define RUN 0
#define SUBMIT 1

typedef void (*MunitTestFunc)(void);
typedef int (*MunitFlagFunc)(void);

typedef struct {
    const char *name;
    MunitTestFunc func;
    MunitFlagFunc flag;
} MunitTest;

typedef struct {
    const char *name;
    MunitTest *tests;
} MunitSuite;

static int munit_current_failed = 0;
static int munit_assertions_failed = 0;

#define munit_fail(message) \
    do { \
        printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, (message)); \
        munit_assertions_failed++; \
        munit_current_failed = 1; \
        return; \
    } while (0)

#define munit_assert_true(expr, ...) \
    do { \
        if (!(expr)) { \
            munit_fail("expected " #expr " to be true"); \
        } \
    } while (0)

#define munit_assert_false(expr, ...) \
    do { \
        if (expr) { \
            munit_fail("expected " #expr " to be false"); \
        } \
    } while (0)

#define munit_assert_null(expr, ...) \
    do { \
        if ((expr) != NULL) { \
            munit_fail("expected " #expr " to be NULL"); \
        } \
    } while (0)

#define munit_assert_not_null(expr, ...) \
    do { \
        if ((expr) == NULL) { \
            munit_fail("expected " #expr " not to be NULL"); \
        } \
    } while (0)

/* Generic integer-like comparison: store in the asserted type, print with a
   promoted type so printf formats always match. */
#define munit_assert_intlike(actual, op, expected, store_t, print_t, fmt, ...) \
    do { \
        store_t munit_a_store = (store_t)(actual); \
        store_t munit_b_store = (store_t)(expected); \
        if (!(munit_a_store op munit_b_store)) { \
            printf("FAIL %s:%d: expected " fmt " %s " fmt ", got " fmt "\n", \
                   __FILE__, __LINE__, (print_t)munit_b_store, #op, \
                   (print_t)munit_a_store, (print_t)munit_a_store); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_char(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, char, int, "%d", ##__VA_ARGS__)
#define munit_assert_uchar(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, unsigned char, unsigned int, "%u", ##__VA_ARGS__)
#define munit_assert_schar(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, signed char, int, "%d", ##__VA_ARGS__)
#define munit_assert_short(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, short, int, "%d", ##__VA_ARGS__)
#define munit_assert_ushort(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, unsigned short, unsigned int, "%u", ##__VA_ARGS__)
#define munit_assert_int(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, int, long long, "%lld", ##__VA_ARGS__)
#define munit_assert_uint(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, unsigned int, unsigned long long, "%llu", ##__VA_ARGS__)
#define munit_assert_long(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, long, long, "%ld", ##__VA_ARGS__)
#define munit_assert_ulong(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, unsigned long, unsigned long, "%lu", ##__VA_ARGS__)
#define munit_assert_int8(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, int8_t, int, "%d", ##__VA_ARGS__)
#define munit_assert_uint8(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, uint8_t, unsigned int, "%u", ##__VA_ARGS__)
#define munit_assert_int16(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, int16_t, int, "%d", ##__VA_ARGS__)
#define munit_assert_uint16(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, uint16_t, unsigned int, "%u", ##__VA_ARGS__)
#define munit_assert_int32(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, int32_t, long long, "%lld", ##__VA_ARGS__)
#define munit_assert_uint32(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, uint32_t, unsigned long long, "%llu", ##__VA_ARGS__)
#define munit_assert_int64(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, int64_t, long long, "%lld", ##__VA_ARGS__)
#define munit_assert_uint64(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, uint64_t, unsigned long long, "%llu", ##__VA_ARGS__)
#define munit_assert_size(actual, op, expected, ...) \
    munit_assert_intlike(actual, op, expected, size_t, unsigned long long, "%llu", ##__VA_ARGS__)

#define munit_assert_double(actual, op, expected, ...) \
    do { \
        double munit_a = (double)(actual); \
        double munit_b = (double)(expected); \
        if (!(munit_a op munit_b)) { \
            printf("FAIL %s:%d: expected %s is %g, got %g\n", \
                   __FILE__, __LINE__, #op, munit_b, munit_a); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_double_equal(actual, expected, ...) \
    do { \
        double munit_a = (double)(actual); \
        double munit_b = (double)(expected); \
        double munit_d = fabs(munit_a - munit_b); \
        double munit_scale = fmax(1.0, fabs(munit_b)); \
        if (munit_d > 1e-6 * munit_scale) { \
            printf("FAIL %s:%d: expected %.12g, got %.12g\n", \
                   __FILE__, __LINE__, munit_b, munit_a); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_ptr_equal(actual, expected, ...) \
    do { \
        const void *munit_a = (const void *)(actual); \
        const void *munit_b = (const void *)(expected); \
        if (munit_a != munit_b) { \
            printf("FAIL %s:%d: expected pointer %p, got %p\n", \
                   __FILE__, __LINE__, munit_b, munit_a); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_ptr_not_equal(actual, expected, ...) \
    do { \
        const void *munit_a = (const void *)(actual); \
        const void *munit_b = (const void *)(expected); \
        if (munit_a == munit_b) { \
            printf("FAIL %s:%d: expected a different pointer than %p\n", \
                   __FILE__, __LINE__, munit_a); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_string_equal(actual, expected, ...) \
    do { \
        const char *munit_a = (actual); \
        const char *munit_b = (expected); \
        if (munit_a == NULL || munit_b == NULL || strcmp(munit_a, munit_b) != 0) { \
            printf("FAIL %s:%d: expected \"%s\", got \"%s\"\n", \
                   __FILE__, __LINE__, munit_b ? munit_b : "(null)", \
                   munit_a ? munit_a : "(null)"); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_case(flag, name, ...) \
    static int munit_flag_##name(void) { return (flag); } \
    static void name(void) __VA_ARGS__

#define munit_test(name, func) { name, func, munit_flag_##func }
#define munit_null_test { NULL, NULL, NULL }
#define munit_suite(name, tests) { name, tests }

static int munit_suite_main(
    const MunitSuite *suite,
    void *params,
    int argc,
    char *argv[]
) {
    (void)params;
    (void)argc;
    (void)argv;
    int include_submit = getenv("BOOTDEV_SUBMIT") != NULL;
    int passed = 0;
    int failed = 0;
    int skipped = 0;

    printf("Running suite: %s\n", suite->name);
    for (MunitTest *test = suite->tests; test->func != NULL; test++) {
        if (test->flag != NULL && test->flag() == SUBMIT && !include_submit) {
            skipped++;
            continue;
        }
        munit_current_failed = 0;
        test->func();
        if (munit_current_failed) {
            failed++;
        } else {
            passed++;
            printf("PASS %s\n", test->name);
        }
    }
    printf("%d passed, %d failed, %d skipped\n", passed, failed, skipped);
    return failed == 0 ? 0 : 1;
}

#endif
"""


def checks(directory: Path, language: Language, needs_tests: bool) -> list[CheckResult]:
    compiler = c_command()
    version = version_of([compiler, "--version"]) if compiler else None
    return [
        CheckResult(
            "C compiler",
            compiler is not None,
            version or "not found",
            "" if compiler else language.install_hint,
        )
    ]


def run_output(directory: Path, language: Language) -> RunOutcome:
    compiler = c_command()
    if compiler is None:
        raise RuntimeError(language.install_hint)
    entry = source_file(directory, language, tests=False)
    if entry is None:
        raise RuntimeError(f"No C entry file was found in {directory}")
    sources = sorted(path.name for path in directory.glob("*.c") if path.is_file())
    if not sources:
        raise RuntimeError(f"No C source files were found in {directory}")
    binary_dir = Path(tempfile.mkdtemp(prefix="bootdev-c-"))
    binary = binary_dir / "lesson"
    try:
        command = [compiler, *C_FLAGS, *sources, "-lm", "-o", str(binary)]
        compile_result = run_process(command, cwd=directory)
        if compile_result.returncode != 0:
            return RunOutcome(
                ok=False,
                stderr=combined_output(compile_result),
                command=command,
            )
        result = run_process([str(binary)], cwd=directory)
        return RunOutcome(
            ok=result.returncode == 0,
            stdout=result.stdout or "",
            stderr=result.stderr or "",
            command=command,
        )
    finally:
        shutil.rmtree(binary_dir, ignore_errors=True)


def run_tests(
    directory: Path, language: Language, lesson: dict, include_submit: bool
) -> RunOutcome:
    compiler = c_command()
    if compiler is None:
        raise RuntimeError(language.install_hint)
    with lesson_copy(directory, lesson) as copy:
        (copy / "munit.h").write_text(MUNIT_HEADER, encoding="utf-8")
        sources = sorted(path.name for path in copy.glob("*.c") if path.is_file())
        if not sources:
            raise RuntimeError(f"No C source files were found in {directory}")
        binary_dir = Path(tempfile.mkdtemp(prefix="bootdev-c-"))
        binary = binary_dir / "tests"
        try:
            command = [compiler, *C_FLAGS, *sources, "-lm", "-o", str(binary)]
            compile_result = run_process(command, cwd=copy)
            if compile_result.returncode != 0:
                return RunOutcome(
                    ok=False,
                    stdout=combined_output(compile_result),
                    command=command,
                )
            env = os.environ.copy()
            if include_submit:
                env["BOOTDEV_SUBMIT"] = "1"
            result = run_process([str(binary)], cwd=copy, env=env)
            return RunOutcome(
                ok=result.returncode == 0,
                stdout=combined_output(result),
                command=command,
            )
        finally:
            shutil.rmtree(binary_dir, ignore_errors=True)
