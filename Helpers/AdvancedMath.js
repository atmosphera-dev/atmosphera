// AdvancedMath.js - Lightweight math library for Atmosphera Calculator
// Provides advanced mathematical functions beyond basic arithmetic

// Helper function to convert degrees to radians
function toRadians(degrees) {
    return degrees * (Math.PI / 180);
}

// Helper function to convert radians to degrees
function toDegrees(radians) {
    return radians * (180 / Math.PI);
}

// Constants
var constants = {
    PI: Math.PI,
    E: Math.E,
    LN2: Math.LN2,
    LN10: Math.LN10,
    LOG2E: Math.LOG2E,
    LOG10E: Math.LOG10E,
    SQRT1_2: Math.SQRT1_2,
    SQRT2: Math.SQRT2
};

// The names an expression may use. Functions list how many arguments they take.
var expressionConstants = new Map([["pi", Math.PI], ["e", Math.E]]);
var expressionFunctions = new Map([
    ["sin", { min: 1, max: 1, apply: Math.sin }],
    ["cos", { min: 1, max: 1, apply: Math.cos }],
    ["tan", { min: 1, max: 1, apply: Math.tan }],
    ["asin", { min: 1, max: 1, apply: Math.asin }],
    ["acos", { min: 1, max: 1, apply: Math.acos }],
    ["atan", { min: 1, max: 1, apply: Math.atan }],
    ["atan2", { min: 2, max: 2, apply: Math.atan2 }],
    ["sind", { min: 1, max: 1, apply: x => Math.sin(toRadians(x)) }],
    ["cosd", { min: 1, max: 1, apply: x => Math.cos(toRadians(x)) }],
    ["tand", { min: 1, max: 1, apply: x => Math.tan(toRadians(x)) }],
    ["sinh", { min: 1, max: 1, apply: Math.sinh }],
    ["cosh", { min: 1, max: 1, apply: Math.cosh }],
    ["tanh", { min: 1, max: 1, apply: Math.tanh }],
    ["asinh", { min: 1, max: 1, apply: Math.asinh }],
    ["acosh", { min: 1, max: 1, apply: Math.acosh }],
    ["atanh", { min: 1, max: 1, apply: Math.atanh }],
    ["log", { min: 1, max: 1, apply: Math.log10 }],
    ["ln", { min: 1, max: 1, apply: Math.log }],
    ["exp", { min: 1, max: 1, apply: Math.exp }],
    ["pow", { min: 2, max: 2, apply: Math.pow }],
    ["sqrt", { min: 1, max: 1, apply: Math.sqrt }],
    ["cbrt", { min: 1, max: 1, apply: Math.cbrt }],
    ["abs", { min: 1, max: 1, apply: Math.abs }],
    ["floor", { min: 1, max: 1, apply: Math.floor }],
    ["ceil", { min: 1, max: 1, apply: Math.ceil }],
    ["round", { min: 1, max: 1, apply: Math.round }],
    ["trunc", { min: 1, max: 1, apply: Math.trunc }],
    ["min", { min: 1, max: Infinity, apply: Math.min }],
    ["max", { min: 1, max: Infinity, apply: Math.max }],
    ["random", { min: 0, max: 0, apply: Math.random }]
]);

// [{type: "number" | "name" | "symbol", value}]. "**" is another way to write "^".
function tokenize(expression) {
    var tokens = [];
    var rest = expression.toLowerCase().trim();
    while (rest !== "") {
        var match;
        if ((match = /^(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?/.exec(rest)))
            tokens.push({ type: "number", value: parseFloat(match[0]) });
        else if ((match = /^[a-z][a-z0-9]*/.exec(rest)))
            tokens.push({ type: "name", value: match[0] });
        else if ((match = /^(?:\*\*|[-+*\/%^(),])/.exec(rest)))
            tokens.push({ type: "symbol", value: match[0] === "**" ? "^" : match[0] });
        else
            throw new Error("Unexpected character");
        rest = rest.slice(match[0].length).trim();
    }
    return tokens;
}

// Each parse function reads its part of cursor.tokens and returns its value.
//   sum     = product (("+" | "-") product)*
//   product = signed (("*" | "/" | "%") signed)*
//   signed  = ("+" | "-") signed | power
//   power   = primary ("^" signed)?
//   primary = number | constant | function "(" arguments ")" | "(" sum ")"
// So powers group from the right and bind tighter than a sign: -2^2 is -4.
function takeSymbol(cursor, symbols) {
    var token = cursor.tokens[cursor.position];
    if (!token || token.type !== "symbol" || symbols.indexOf(token.value) === -1)
        return "";
    cursor.position++;
    return token.value;
}

function expectSymbol(cursor, symbol) {
    if (!takeSymbol(cursor, [symbol]))
        throw new Error("Expected " + symbol);
}

function parseSum(cursor) {
    var value = parseProduct(cursor);
    var operator;
    while ((operator = takeSymbol(cursor, ["+", "-"]))) {
        var operand = parseProduct(cursor);
        value = operator === "+" ? value + operand : value - operand;
    }
    return value;
}

function parseProduct(cursor) {
    var value = parseSigned(cursor);
    var operator;
    while ((operator = takeSymbol(cursor, ["*", "/", "%"]))) {
        var operand = parseSigned(cursor);
        value = operator === "*" ? value * operand : operator === "/" ? value / operand : value % operand;
    }
    return value;
}

function parseSigned(cursor) {
    var sign = takeSymbol(cursor, ["+", "-"]);
    if (!sign)
        return parsePower(cursor);
    var value = parseSigned(cursor);
    return sign === "-" ? -value : value;
}

function parsePower(cursor) {
    var base = parsePrimary(cursor);
    return takeSymbol(cursor, ["^"]) ? Math.pow(base, parseSigned(cursor)) : base;
}

function parsePrimary(cursor) {
    if (takeSymbol(cursor, ["("])) {
        var value = parseSum(cursor);
        expectSymbol(cursor, ")");
        return value;
    }
    var token = cursor.tokens[cursor.position++];
    if (token && token.type === "number")
        return token.value;
    if (token && token.type === "name") {
        if (expressionConstants.has(token.value))
            return expressionConstants.get(token.value);
        if (expressionFunctions.has(token.value))
            return parseCall(cursor, expressionFunctions.get(token.value));
    }
    throw new Error("Expected a value");
}

function parseCall(cursor, definition) {
    var values = [];
    expectSymbol(cursor, "(");
    if (!takeSymbol(cursor, [")"])) {
        do {
            values.push(parseSum(cursor));
        } while (takeSymbol(cursor, [","]));
        expectSymbol(cursor, ")");
    }
    if (values.length < definition.min || values.length > definition.max)
        throw new Error("Wrong number of arguments");
    return definition.apply.apply(null, values);
}

// Evaluate a whole expression to a finite number, or throw.
function evaluate(expression) {
    try {
        var cursor = { tokens: tokenize(expression), position: 0 };
        var result = parseSum(cursor);
        if (cursor.position !== cursor.tokens.length)
            throw new Error("Unexpected text after the expression");
        if (!isFinite(result))
            throw new Error("Invalid result");
        return result;
    } catch (error) {
        throw new Error("Evaluation failed: " + error.message);
    }
}

// Format result for display
function formatResult(result) {
    if (Number.isInteger(result)) {
        return result.toString();
    }

    // Handle very large or very small numbers
    if (Math.abs(result) >= 1e15 || (Math.abs(result) < 1e-6 && result !== 0)) {
        return result.toExponential(6);
    }

    // Normal decimal formatting
    return parseFloat(result.toFixed(10)).toString();
}

// Get list of available functions for help
function getAvailableFunctions() {
    return [
        // Basic arithmetic: +, -, *, /, %, ^, ()

        // Trigonometric functions
        "sin(x), cos(x), tan(x) - trigonometric functions (radians)",
        "sind(x), cosd(x), tand(x) - trigonometric functions (degrees)",
        "asin(x), acos(x), atan(x) - inverse trigonometric",
        "atan2(y, x) - two-argument arctangent",

        // Hyperbolic functions
        "sinh(x), cosh(x), tanh(x) - hyperbolic functions",
        "asinh(x), acosh(x), atanh(x) - inverse hyperbolic",

        // Logarithmic and exponential
        "log(x) - base 10 logarithm",
        "ln(x) - natural logarithm",
        "exp(x) - e^x",
        "pow(x, y) - x^y",

        // Root functions
        "sqrt(x) - square root",
        "cbrt(x) - cube root",

        // Rounding and absolute
        "abs(x) - absolute value",
        "floor(x), ceil(x), round(x), trunc(x)",

        // Min/Max/Random
        "min(a, b, ...), max(a, b, ...)",
        "random() - random number 0-1",

        // Constants
        "pi, e - mathematical constants"
    ];
}
