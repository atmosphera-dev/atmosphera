.pragma library

// The Settings portal's namespace filters: an exact namespace, or complete
// leading sections followed by ".*". No filter, or an empty one, means all.
function matches(filter, namespace) {
    if (filter === "" || filter === namespace)
        return true;
    if (!filter.endsWith(".*"))
        return false;
    var sections = filter.slice(0, -2).split(".");
    if (sections.some(section => section === "" || section.indexOf("*") !== -1))
        return false;
    return namespace.startsWith(sections.join(".") + ".");
}

function includesNamespace(filters, namespace) {
    var list = Array.from(filters || []);
    return list.length === 0 || list.some(filter => matches(filter, namespace));
}
