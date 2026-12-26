"""Small integer expressions compiled to bounded postfix operations for the player."""

import re

# Keep opcode numbers in sync with host/mod_formula.h.
UNARY = {"-": 2, "!": 3}
BINARY = {
    op: (level, opcode)
    for opcode, (level, op) in enumerate(
        [
            (5, "+"),
            (5, "-"),
            (6, "*"),
            (6, "/"),
            (6, "%"),
            (4, "<"),
            (4, "<="),
            (4, ">"),
            (4, ">="),
            (3, "=="),
            (3, "!="),
            (2, "&&"),
            (1, "||"),
        ],
        5,
    )
}
FUNCTIONS = {"abs": (4, 1), "min": (18, 2), "max": (19, 2), "pick": (20, 3), "clamp": (21, 3)}
TOKEN = re.compile(r"\s*(\{[a-z][a-z0-9_-]*\}|[a-z][a-z0-9_]*|[0-9]+|<=|>=|==|!=|&&|\|\||[-+*/%<>()!,])")


def compile_formula(source, variables):
    """Compile without invoking Python's expression parser, imports or a script engine."""
    source = source.strip()
    tokens = []
    i = 0
    while i < len(source):
        match = TOKEN.match(source, i)
        if not match or len(tokens) >= 128:
            raise ValueError(f"Invalid formula or too many tokens at column {i + 1}")
        tokens.append(match[1])
        i = match.end()
    tokens.append("")
    cursor = 0
    program = []

    def take(expected=None):
        nonlocal cursor
        token = tokens[cursor]
        if not token or (expected and token != expected):
            raise ValueError(f"Expected {expected or 'a value'} in formula")
        cursor += 1
        return token

    def expression(minimum=1, depth=0):
        if depth > 16:
            raise ValueError("Formula nested too deeply")
        token = take()
        if token.isdecimal():
            value = int(token)
            if value > 1000000:
                raise ValueError("Formula constants must be within one million")
            program.extend((0, value))
        elif token in UNARY:
            expression(7, depth + 1)
            program.append(UNARY[token])
        elif token == "(":  # noqa: S105 - token is a formula lexeme, not a secret
            expression(1, depth + 1)
            take(")")
        elif token in FUNCTIONS and tokens[cursor] == "(":
            op, arity = FUNCTIONS[token]
            take("(")
            for n in range(arity):
                if n:
                    take(",")
                expression(1, depth + 1)
            take(")")
            program.append(op)
        else:
            name = token.strip("{}")
            if name not in variables:
                raise ValueError(f"Unknown formula variable {name}")
            program.extend((1, variables[name]))
        while tokens[cursor] in BINARY:
            level, op = BINARY[tokens[cursor]]
            if level < minimum:
                break
            take()
            expression(level + 1, depth + 1)
            program.append(op)

    expression()
    if tokens[cursor] or len(program) > 128:
        raise ValueError("Invalid formula or too many operations")
    return program
