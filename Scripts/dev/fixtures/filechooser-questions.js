.import "../../../Services/Files/FileReplaceState.js" as Replace
.import "../../../Modules/FileChooser/FileQuestionState.js" as Question

function build(root) {
    root.step(() => true, function() {
        var tr = (key, args) => ({key: key, args: args}), trp = (key, count) => ({key: key, count: count});
        root.same("questions.delete-one-title", Question.deleteTitle([{name: "A very long.txt"}], tr, trp),
                  {key: "widgets.file-picker.delete-file-title", args: {name: "A very long.txt"}});
        root.same("questions.delete-many-title", Question.deleteTitle([{}, {}], tr, trp),
                  {key: "widgets.file-picker.delete-items-title", count: 2});
        root.same("questions.replace-location", Question.replacementLocation("/one/Coast/Dunes.png"), {name: "Dunes.png", folder: "Coast"});
        root.same("questions.replace-root", Question.replacementLocation("/Dunes.png"), {name: "Dunes.png", folder: "/"});
        root.same("questions.replace-uri", Question.replacementLocation("file:///one/Coast%20%FF/Dunes%20%FE.png"),
                  {name: "Dunes \ufffd.png", folder: "Coast \ufffd"});
        root.same("questions.replace-empty", Question.replacementLocation(""), {name: "", folder: "/"});
        var known = ["/one/a.txt", "/one/b.txt", "/one/c.txt"];
        var approved = Replace.approve([], known, false);
        root.same("questions.approve-one", approved, [known[0]]);
        root.same("questions.remaining-order", Replace.remaining(known, approved), known.slice(1));
        root.same("questions.approve-known-all", Replace.approve(approved, known.slice(1), true), known);
        root.same("questions.late-path-asks", Replace.remaining(known.concat("/one/d.txt"), Replace.approve([], known, true)), ["/one/d.txt"]);
        root.same("questions.path-not-leaf", Replace.remaining(["/two/a.txt"], approved), ["/two/a.txt"]);
        root.same("questions.literal-paths", Replace.remaining(["/one/%20.txt", "/one/ .txt"], ["/one/ .txt"]), ["/one/%20.txt"]);
        root.same("questions.approval-dedup", Replace.approve(approved, known, true), known);
        root.same("questions.inputs-unchanged", [known, approved], [["/one/a.txt", "/one/b.txt", "/one/c.txt"], ["/one/a.txt"]]);
        root.same("questions.empty-approval", Replace.approve([], [], true), []);
        var items = known.concat("/one/d.txt", "/one/e.txt").map(path => ({path: path}));
        root.same("questions.item-exact-path", Replace.itemForPath(items, "/one/b.txt"), items[1]);
        root.same("questions.item-absent", Replace.itemForPath(items, "/two/b.txt"), null);
        root.same("questions.first-three-and-count", Question.summary(items), {items: items.slice(0, 3), remaining: 2});
        root.same("questions.no-extra-count", Question.summary(items.slice(0, 1)), {items: items.slice(0, 1), remaining: 0});
        root.same("questions.empty-summary", Question.summary([]), {items: [], remaining: 0});
        var size = n => "size " + n, date = n => "date " + Number(new Date(n));
        root.same("questions.details", Question.details({size: 0, modified: 1000}, size, date), "size 0, date 1000");
        root.same("questions.folder-no-size", Question.details({directory: true, size: 4096, modified: 1000}, size, date), "date 1000");
        root.same("questions.unknown-no-invented-facts", [null, {}, {size: NaN, modified: "invalid"}, {size: null, modified: null}].map(item => Question.details(item, size, date)), ["", "", "", ""]);
    });
}
