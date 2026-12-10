"""Compile-and-run tests for the injected C munit harness."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bootdev_starters.languages import c_command, language_for
from bootdev_starters.localrun.c_runner import run_output, run_tests

HEADER = '#include "munit.h"\n#include <math.h>\n#include <stdint.h>\n#include <string.h>\n'

PASSING_MAIN = HEADER + r"""
uint64_t get_small(void) { return 80; }
uint8_t get_byte(void) { return 0x34; }

munit_case(RUN, test_int_family, {
  munit_assert_int(3 + 4, ==, 7, "addition");
  munit_assert_uint(5u, ==, 5u, "unsigned");
  munit_assert_ulong(9UL, ==, 9, "unsigned long");
  munit_assert_uchar((unsigned char)42, ==, 42, "uchar");
  munit_assert_uint8(get_byte(), ==, 0x34, "byte");
  munit_assert_uint16(0x1234, ==, 4660, "u16");
  munit_assert_uint32(0x9ABCDEF0u, ==, 2596069104u, "u32");
  munit_assert_uint64(get_small(), ==, 80, "u64");
  munit_assert_size(sizeof(int) >= 2, ==, 1, "size");
  munit_assert_size(sizeof(int), >, 1);
});

munit_case(RUN, test_float_and_bool, {
  double value = 3.25;
  munit_assert_double(value, ==, 3.25, "double swap");
  munit_assert_double_equal(11.0 / 3.0, 3.666667, "average");
  munit_assert_true(1, "true with message");
  munit_assert_false(0, "false with message");
});

munit_case(RUN, test_pointers_and_null, {
  int target = 0;
  int *ptr = &target;
  void *nothing = nullptr;
  munit_assert_ptr_equal(ptr, &target, "same address");
  munit_assert_null(nothing, "nullptr is null");
  munit_assert_not_null(ptr, "ptr is set");
  munit_assert_string_equal("root", "root", "name");
});

munit_case(SUBMIT, test_submit_only, {
  munit_assert_int(1, ==, 1, "submit case");
});

int main(void) {
  MunitTest tests[] = {
      munit_test("/int_family", test_int_family),
      munit_test("/float_and_bool", test_float_and_bool),
      munit_test("/pointers_and_null", test_pointers_and_null),
      munit_test("/submit_only", test_submit_only),
      munit_null_test,
  };
  MunitSuite suite = munit_suite("harness", tests);
  return munit_suite_main(&suite, NULL, 0, NULL);
}
"""

FAILING_MAIN = HEADER + r"""
munit_case(RUN, test_wrong_u64, {
  uint64_t value = 81;
  munit_assert_uint64(value, ==, 80, "expected 80");
});

int main(void) {
  MunitTest tests[] = {
      munit_test("/wrong", test_wrong_u64),
      munit_null_test,
  };
  MunitSuite suite = munit_suite("harness", tests);
  return munit_suite_main(&suite, NULL, 0, NULL);
}
"""

C20_MAIN = r"""
#include <stddef.h>
#include <stdio.h>
int main(void) {
  void *p = nullptr;
  if (p != NULL) return 1;
  puts("nullptr ok");
  return 0;
}
"""


def lesson_dict() -> dict:
    return {
        "uuid": "c-test",
        "type": "type_code_tests",
        "lessonDataCodeTests": {"progLang": "c", "starterFiles": []},
    }


@unittest.skipUnless(c_command(), "no C compiler available")
class CRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        language = language_for("c")
        if language is None:
            raise AssertionError("C language spec missing")
        self.language = language
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_main(self, content: str) -> None:
        (self.directory / "main.c").write_text(content, encoding="utf-8")

    def test_all_macros_pass_and_submit_is_gated(self) -> None:
        self.write_main(PASSING_MAIN)
        outcome = run_tests(self.directory, self.language, lesson_dict(), False)
        self.assertTrue(outcome.ok, outcome.stdout)
        self.assertIn("3 passed, 0 failed, 1 skipped", outcome.stdout)

        outcome = run_tests(self.directory, self.language, lesson_dict(), True)
        self.assertTrue(outcome.ok, outcome.stdout)
        self.assertIn("4 passed, 0 failed, 0 skipped", outcome.stdout)

    def test_failing_assertion_is_reported(self) -> None:
        self.write_main(FAILING_MAIN)
        outcome = run_tests(self.directory, self.language, lesson_dict(), True)
        self.assertFalse(outcome.ok)
        self.assertIn("0 passed, 1 failed", outcome.stdout)

    def test_output_lesson_compiles_with_nullptr(self) -> None:
        self.write_main(C20_MAIN)
        outcome = run_output(self.directory, self.language)
        self.assertTrue(outcome.ok, outcome.stderr)
        self.assertEqual(outcome.stdout.strip(), "nullptr ok")


if __name__ == "__main__":
    unittest.main()
