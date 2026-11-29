/* xpp_text's one join, hex digits and quoting for our files (W911): each
   replaces a copy the core had, so the cases pin what those copies gave. */
#include "xpptest.h"
#include "xpp_text.h"

#include <array>
#include <string>
#include <vector>

TEST_CASE("test_text_helpers")
{
    /* join: one separator, or the last one given ("a, b or c") */
    const std::vector<std::string> none;
    const std::vector<std::string> one{"a"};
    const std::vector<std::string> two{"a", "b"};
    const std::vector<std::string> three{"a", "b", "c"};
    CHECK_STR(xpp::join_parts(none, ", ").c_str(), "");
    CHECK_STR(xpp::join_parts(one, ", ", " or ").c_str(), "a");
    CHECK_STR(xpp::join_parts(two, ", ", " or ").c_str(), "a or b");
    CHECK_STR(xpp::join_parts(three, ", ", " or ").c_str(), "a, b or c");
    CHECK_STR(xpp::join_parts(three, " ").c_str(), "a b c");

    /* hex: lowercase digits, two per byte */
    std::string digits;
    xpp::append_hex(digits, 0xab);
    xpp::append_hex(digits, 0x09);
    CHECK_STR(digits.c_str(), "ab09");
    const std::array<unsigned char, 3> bytes{0xde, 0xad, 0x0f};
    CHECK_STR(xpp::hex(bytes).c_str(), "dead0f");

    /* quoting for our files: " and \ escaped, everything else as it is */
    CHECK_STR(xpp::quote_text("a\"b\\c").c_str(), "\"a\\\"b\\\\c\"");
    CHECK_STR(xpp::quote_text("plain text").c_str(), "\"plain text\"");
    CHECK_STR(xpp::quote_text("").c_str(), "\"\"");

    TEST_REPORT("test_text_helpers");
}
