.pragma library

function filteredPictures(pictures, count, filterText, favoritePaths = []) {
    const needle = filterText.trim().toLowerCase();
    const favoriteSet = new Set(favoritePaths);
    const favorites = [];
    const entries = [];
    for (let i = 0; i < count; i++) {
        const name = pictures.get(i, "fileName");
        if (name.toLowerCase().includes(needle)) {
            const path = pictures.get(i, "filePath");
            (favoriteSet.has(path) ? favorites : entries).push({ name, path });
        }
    }
    return favorites.concat(entries);
}

function navigationIndex(command, index, count, pageSize) {
    if (count <= 0)
        return -1;
    if (command === "home")
        return 0;
    if (command === "end")
        return count - 1;
    if (command === "page-up")
        return Math.max(0, index - pageSize);
    if (command === "page-down")
        return Math.min(count - 1, index + pageSize);
    return -1;
}
