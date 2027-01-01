.pragma library

// Whether the names of all steps fit beside each other. The current one is bold and
// wider, so this asks for the widest case: the row looks the same on every step.
// names: [{regular, bold}] in pixels; rest: everything in the row that is not a name.
function namesFit(names, rest, available) {
    const regular = names.reduce((sum, name) => sum + name.regular, rest);
    return names.every(name => regular - name.regular + name.bold <= available);
}

// Whether the step still gets at least as much height as its header, which stands
// above it. others: the heights of everything else in the same column.
function headerFits(available, others, spacing, header) {
    const taken = others.reduce((sum, height) => sum + height + spacing, 0);
    return available - taken - header - spacing >= header;
}
