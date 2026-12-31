.pragma library

// Cuts long Markdown into pieces that can be laid out one by one and together
// look like the whole: the same words, and between two pieces the gap that
// Qt leaves between two paragraphs.
//
// split(text, size) -> [text]
//   Pieces end at a blank line, once they have `size` characters. A piece
//   starts only with a paragraph or a line break tag. Blocks that Qt spaces
//   differently (headings, tables, rules, code) and lists stay behind the
//   block before them, and nothing that spans blank lines (a list, a code
//   block, a comment) is cut. Link definitions go to every piece.

var _listItem = /^(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)/;
var _fence = /^ {0,3}(`{3,}|~{3,})/;
var _definition = /^ {0,3}\[(?:[^\]\\]|\\.)+\]:[ \t]*\S/;

// Whether Qt puts the paragraph gap above a block that starts like this.
function _hasOwnGap(line, next) {
  if (/^<br\s*\/?>/i.test(line))
    return true;
  if (/^[\s#|<>=]/.test(line) || _fence.test(line) || /^([-*_])(?:[ \t]*\1){2,}[ \t]*$/.test(line) || _definition.test(line))
    return false;
  // A line of dashes or equals signs below makes it a heading or a table.
  return !/^[ \t]*[|:=-][ \t|:=-]*$/.test(next);
}

// Qt drops the margins of the first block in a text, so the block after it
// has to bring its own gap too.
function _startsPiece(lines, at) {
  if (lines[at].trim() === "" || _listItem.test(lines[at]) || !_hasOwnGap(lines[at], lines[at + 1] || ""))
    return false;
  var next = at;
  while (next < lines.length && lines[next].trim() !== "" && !(next > at && _listItem.test(lines[next])))
    ++next;
  while (next < lines.length && (lines[next].trim() === "" || _definition.test(lines[next])))
    ++next;
  return next >= lines.length || _hasOwnGap(lines[next], lines[next + 1] || "");
}

function _joined(lines) {
  return lines.join("\n").replace(/\s+$/, "");
}

function split(text, size) {
  var lines = String(text || "").split("\n");
  var pieces = [];
  var definitions = [];
  var piece = [];
  var length = 0;
  var fence = "";
  var comment = false;
  for (var i = 0; i < lines.length; ++i) {
    var line = lines[i];
    var open = fence !== "" || comment;
    if (!open && length >= size && lines[i - 1].trim() === "" && _startsPiece(lines, i)) {
      pieces.push(_joined(piece));
      piece = [];
      length = 0;
    }
    if (fence) {
      if (new RegExp("^ {0,3}" + fence[0] + "{" + fence.length + ",}[ \\t]*$").test(line))
        fence = "";
    } else if (comment) {
      comment = line.indexOf("-->") < 0;
    } else {
      var ticks = _fence.exec(line);
      if (ticks)
        fence = ticks[1];
      else if (_definition.test(line))
        definitions.push(line);
      comment = line.lastIndexOf("<!--") > line.lastIndexOf("-->");
    }
    piece.push(line);
    length += line.length + 1;
  }
  if (piece.join("").trim())
    pieces.push(_joined(piece));
  if (pieces.length > 1 && definitions.length)
    return pieces.map(part => part + "\n\n" + definitions.join("\n"));
  return pieces;
}

// Roughly how high a piece will be, for the scroll bar until it is laid out.
function estimatedHeight(text, charactersPerLine, lineHeight, gap) {
  var perLine = Math.max(1, charactersPerLine);
  var height = -gap;
  text.split(/\n\s*\n|\n(?=(?:[-*+]|\d{1,9}[.)])[ \t])/).forEach(function (block) {
    if (block.trim())
      height += gap + lineHeight * Math.ceil(block.length / perLine);
  });
  return Math.max(lineHeight, height);
}
