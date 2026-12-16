"""Fancy bold letters (Unicode "mathematical" alphabets) for headings."""


def _conv(text: str, upper: int, lower: int, digit: int) -> str:
    out = []
    for ch in str(text):
        if "A" <= ch <= "Z":
            out.append(chr(upper + ord(ch) - 65))
        elif "a" <= ch <= "z":
            out.append(chr(lower + ord(ch) - 97))
        elif "0" <= ch <= "9":
            out.append(chr(digit + ord(ch) - 48))
        else:
            out.append(ch)
    return "".join(out)


def bold_serif(text) -> str:
    """Here is -> 𝐇𝐞𝐫𝐞 𝐢𝐬"""
    return _conv(text, 0x1D400, 0x1D41A, 0x1D7CE)


def bold_sans(text) -> str:
    """Part 1 -> 𝗣𝗮𝗿𝘁 𝟭"""
    return _conv(text, 0x1D5D4, 0x1D5EE, 0x1D7EC)
