import QtQuick
import QtTest
import "../../../Helpers/MarkdownBlocks.js" as Blocks

TestCase {
  name: "MarkdownBlocks"

  function test_cuts_before_paragraphs_only() {
    compare(Blocks.split("One.\n\nTwo\nlines.\n\n**Three**\n\n<br/><h2>4</h2><br/>\n\nFive.", 1), ["One.", "Two\nlines.", "**Three**", "<br/><h2>4</h2><br/>", "Five."]);
    compare(Blocks.split("One.\n\n1. a\n\n2. b\n\nTwo.", 1), ["One.\n\n1. a\n\n2. b", "Two."]);
    compare(Blocks.split("- a\n\n  more\n\n- b\n\nTwo.", 1), ["- a\n\n  more\n\n- b", "Two."]);
  }

  // Qt spaces these differently than a paragraph.
  function test_other_blocks_stay_behind_data() {
    return ["### Title", "Title\n---", "| a | b |\n|---|---|", "a | b\n--|--", "---", "* * *", "```\na\n\nb\n```", "    code", "> quote", "<table></table>"].map(block => ({
      tag: block.replace(/\n/g, "~"),
      block: block
    }));
  }
    function test_other_blocks_stay_behind(data) {
    compare(Blocks.split("One.\n\n" + data.block, 1), ["One.\n\n" + data.block]);
  }

    // The first block of a text has no margins, so a heading can't follow it.
    function test_no_heading_right_after_the_start() {
    compare(Blocks.split("One.\n\nTwo.\n\n### Title\n\nThree.\n\nFour.", 1), ["One.\n\nTwo.\n\n### Title", "Three.", "Four."]);
  }

    function test_open_blocks_are_not_cut() {
    compare(Blocks.split("~~~\n```\n\nOne.\n\n~~~\n\nTwo.", 1), ["~~~\n```\n\nOne.\n\n~~~", "Two."]);
    compare(Blocks.split("One. <!-- a\n\nb\n\nc -->\n\nTwo.", 1), ["One. <!-- a\n\nb\n\nc -->", "Two."]);
  }

    function test_size() {
    compare(Blocks.split("One.\n\nTwo.\n\nThree.", 7), ["One.\n\nTwo.", "Three."]);
    compare(Blocks.split("One.\n\n\n\nTwo.", 1), ["One.", "Two."]);
    compare(Blocks.split("One.\n\nTwo.", 1000), ["One.\n\nTwo."]);
    for (const empty of ["", null, "\n \n"])
    compare(Blocks.split(empty, 1).length, 0);
  }

    function test_link_definitions_reach_every_piece() {
    compare(Blocks.split("See [a].\n\nTwo.\n\n[a]: https://example.org\n", 1), ["See [a].\n\n[a]: https://example.org", "Two.\n\n[a]: https://example.org\n\n[a]: https://example.org"]);
    compare(Blocks.split("One.\n\n```\n[a]: x\n```\n\nTwo.", 1), ["One.\n\n```\n[a]: x\n```", "Two."]);
  }

    function test_estimated_height() {
    compare(Blocks.estimatedHeight("12345678901", 10, 20, 7), 40);
    compare(Blocks.estimatedHeight("One.\n\n- a\n- b", 10, 20, 7), 74);
    compare(Blocks.estimatedHeight("", 0, 20, 7), 20);
  }
  }
