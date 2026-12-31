"""Layer-local filters run on the transparent source before motion and compositing."""

from math import ceil
from itertools import count

_pixel_ids = count()
PIXEL_MODES = ("Constant", "Once", "Repeat", "Back and forth")

DISSOLVE, PIXELATE, BLUR, OPACITY, GRAYSCALE, SEPIA, INVERT = range(16, 23)
COLOR_DISSOLVE = 23
# Label, amount label, unit, default, maximum
FILTERS = {
    DISSOLVE: ("Dissolve", "Dissolved", "%", 100, 100),
    PIXELATE: ("Pixelate", "Block size", "px", 18, 128),
    BLUR: ("Blur", "Blur radius", "px", 6, 60),
    OPACITY: ("Opacity", "Opacity", "%", 60, 100),
    GRAYSCALE: ("Grayscale", "Strength", "%", 100, 100),
    SEPIA: ("Sepia", "Strength", "%", 80, 100),
    INVERT: ("Invert", "Strength", "%", 100, 100),
    COLOR_DISSOLVE: ("Color Dissolve", "Color", "", 0x00FF00, 0xFFFFFF),
}
MODES = ("Constant", "Reveal", "Hide", "Reveal and hide")


# Each block gets a stable removal threshold in [0,1). Registers 0/1
# hold block coordinates, 2/3 hold normalized center coordinates.
_noise = "mod(abs(sin(ld(0)*12.9898+ld(1)*78.233)*43758.5453),1)"
_radius = "hypot(ld(2)-0.5,ld(3)-0.5)"
_bolt = "0.5+0.09*sin(ld(3)*12)+0.045*sin(ld(3)*43)+0.026*sin(ld(3)*117)"
# Append patterns to preserve IDs stored in packages.
PATTERNS = {
    "Random": _noise,
    "Checkerboard": f"(mod(ld(0)+ld(1),2)+{_noise})/2",
    "Chase": "mod(3*ld(2)+mod(ld(1),6)/6,1)",
    "Explode": f"1.18*{_radius}+0.16*{_noise}",
    "Lightning": f"0.24*ld(3)+0.96*abs(ld(2)-({_bolt}))+0.08*{_noise}",
    "Wipe right": "ld(2)",
    "Wipe left": "1-ld(2)",
    "Wipe down": "ld(3)",
    "Wipe up": "1-ld(3)",
    "Diagonal": "(ld(2)+ld(3))/2",
    "Blinds": "mod(6*ld(3),1)",
    "Spiral": f"mod(1+(atan2(ld(3)-0.5,ld(2)-0.5)/2/PI)+2*{_radius},1)",
    "Diamond": "abs(ld(2)-0.5)+abs(ld(3)-0.5)",
    "Iris": "1.4142*" + _radius,
    "Clock": "mod(1.25+atan2(ld(3)-0.5,ld(2)-0.5)/2/PI,1)",
}


def threshold(pattern, block):
    expr = tuple(PATTERNS.values())[pattern]
    setup = f"st(4,{block});st(0,floor(X/ld(4)));st(1,floor(Y/ld(4)));"

    if "ld(2)" in expr:
        setup += "st(2,(ld(0)+0.5)/ceil(W/ld(4)));"
    if "ld(3)" in expr:
        setup += "st(3,(ld(1)+0.5)/ceil(H/ld(4)));"
    return f"({setup}clip({expr},0,0.999999))"


def key_slope(tolerance):
    """Use the same soft edge for a still cutout and a timed color key."""
    ramp = max(1, min(43, round(tolerance * 3.6)))
    return round(255 / ramp)


def color_dissolve(rgb, tolerance, start, duration, fps, skip, grid):
    # Match the largest channel difference, including fully enclosed regions.
    r, g, b = rgb >> 16, (rgb >> 8) & 255, rgb & 255
    distance = f"max(abs(r(X,Y)-{r}),max(abs(g(X,Y)-{g}),abs(b(X,Y)-{b})))"
    remaining = f"clip(({distance}-{tolerance})*{key_slope(tolerance)},0,255)/255"
    progress = f"(((N+{skip})/{fps}-({start}))/{duration})"
    rank = threshold(0, grid or 1)
    # Skip noise evaluation while the key is idle or fully applied.
    weight = f"if(lte({progress},0),1,if(gte({progress},1),{remaining},if(lt({rank},{progress}),{remaining},1)))"
    return (
        "format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        f"a='alpha(X,Y)*{weight}':i=nearest"
    )


def valid_filter(values):
    k, amount, mode, seconds, block = values
    if k == COLOR_DISSOLVE:
        return (
            type(amount) is int
            and 0 <= amount <= 0xFFFFFF
            and type(mode) is int
            and 0 <= mode <= 255
            and 0 <= seconds <= 3600
            and 0.05 <= block <= 3600
        )
    if k == PIXELATE:
        return (
            1 <= amount <= 128
            and isinstance(mode, int)
            and (
                mode == 0
                and seconds == block == 0
                or 1 <= mode < len(PIXEL_MODES)
                and 0.1 <= seconds <= 3600
                and 1 <= block <= 128
            )
        )
    return (
        0 <= amount <= FILTERS[k][4]
        and (1 <= block <= 128 if k == DISSOLVE else block == 0)
        and (
            (
                k == DISSOLVE
                and isinstance(mode, int)
                and 0 <= mode < len(MODES) * len(PATTERNS)
                and 0.1 <= seconds <= 3600
            )
            or (k != DISSOLVE and mode == seconds == 0)
        )
    )


def grid_size(start, end, mode, seconds, duration, fps, skip):
    """FFmpeg expression for the block width at zero-based frame N."""
    if not mode or start == end:
        return str(start)
    frames = max(1, round(seconds * fps))
    if mode == 1:
        frames = min(frames, max(1, ceil(duration * fps - 1e-8) - 1))
    t = f"((N+({skip}))/{frames})"
    if mode == 1:
        fraction = f"(({t}+1-abs({t}-1))/2)"
    elif mode == 2:
        fraction = f"({t}-floor({t}))"
    else:
        fraction = f"(1-abs({t}-2*floor({t}/2)-1))"
    return f"round({start}+({end - start})*{fraction})"


def mosaic(start, grid):
    if grid == str(start):
        return f"pixelize=w={start}:h={start}"
    # sendcmd counts frames from one, geq from zero. Each instance must
    # target its own filter, even during overlaps or layered playback.
    name = f"pixelize@p{next(_pixel_ids)}"
    expr = grid.replace("N", "(N-1)")
    return (
        f"sendcmd=c='0 [expr] {name} width {expr},[expr] {name} height {expr}',"
        f"{name}=w={start}:h={start}"
    )


def filters(effects, size, duration=1, fps=20, skip=0):
    chain = []
    grid = None
    for row in effects:
        k, value, mode, seconds, pixel_size = row[:5]
        delay = row[5] if len(row) == 6 else 0
        first = ceil(delay * fps - 1e-8)
        local_skip = skip - first
        if delay >= duration:
            continue
        gate = f":enable='gte(n+{skip},{first})'" if first else ""
        if k not in FILTERS:
            continue
        if k == COLOR_DISSOLVE:
            chain.append(
                color_dissolve(value, mode, seconds, pixel_size, fps, skip, grid)
            )
            continue
        mix = value / 100
        if k == DISSOLVE:
            pattern, mode = divmod(mode, len(MODES))
            last = max(1, ceil(duration * fps - 1e-8) - 1 - first) / fps
            span = min(seconds, last / (2 if mode == 3 else 1))
            if first and mode == 2:
                last = span
            t = f"((N+({local_skip}))/{fps})"
            start = f"max(0,1-{t}/{span})"
            end = f"clip(1-({last}-{t})/{span},0,1)"
            weight = ("1", start, end, f"({start}+{end})")[mode]
            if first:
                weight = f"if(lt(N+{skip},{first}),0,{weight})"
            # Stable spatial noise keeps holes in the same places across frames.
            block = max(1, round(pixel_size * size / 672))
            rank = threshold(pattern, grid or block)
            chain.append(
                "format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
                f"a='alpha(X,Y)*gte({rank},{mix}*{weight})':i=nearest"
            )
        elif k in (BLUR, PIXELATE):
            amount = value * size / 672
            block = max(1, round(amount))
            if amount <= 0:
                continue
            if k == PIXELATE:
                grid = grid_size(
                    block,
                    max(1, round(pixel_size * size / 672)),
                    mode,
                    seconds,
                    duration - first / fps,
                    fps,
                    local_skip,
                )
                op = mosaic(block, grid) + gate
                if first:
                    grid = f"if(lt(N+{skip},{first}),1,{grid})"
            else:
                op = f"gblur=sigma={amount}:steps=2{gate}"
            chain.append(
                f"format=gbrap,premultiply=inplace=1{gate},{op},unpremultiply=inplace=1{gate}"
            )
        elif k == OPACITY:
            chain.append(f"format=rgba,colorchannelmixer=aa={mix}{gate}")
        elif k == INVERT:
            chain.append(
                "format=gbrap,lutrgb="
                + ":".join(f"{c}='val*(1-{mix})+(255-val)*{mix}'" for c in "rgb") + gate
            )
        else:
            matrix = (
                (0.2126, 0.7152, 0.0722) * 3
                if k == GRAYSCALE
                else (0.393, 0.769, 0.189, 0.349, 0.686, 0.168, 0.272, 0.534, 0.131)
            )
            chain.append(
                "format=rgba,colorchannelmixer="
                + ":".join(
                    f"{a}{b}={mix * matrix[3 * i + j] + (1 - mix) * (i == j)}"
                    for i, a in enumerate("rgb")
                    for j, b in enumerate("rgb")
                ) + gate
            )
    return "".join(f",{op}" for op in chain)
