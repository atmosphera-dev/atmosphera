.pragma library

function filteredPictures(pictures, count, filterText) {
    const needle = filterText.trim().toLowerCase();
    const entries = [];
    for (let i = 0; i < count; i++) {
        const name = pictures.get(i, "fileName");
        if (name.toLowerCase().includes(needle))
            entries.push({name, path: pictures.get(i, "filePath")});
    }
    return entries;
}

function navigationIndex(key, index, count, pageSize) {
    if (count <= 0)
        return -1;
    if (key === Qt.Key_Home)
        return 0;
    if (key === Qt.Key_End)
        return count - 1;
    if (key === Qt.Key_PageUp)
        return Math.max(0, index - pageSize);
    if (key === Qt.Key_PageDown)
        return Math.min(count - 1, index + pageSize);
    return -1;
}
