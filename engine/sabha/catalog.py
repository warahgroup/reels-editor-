"""Every effect, transition, caption, text design and sound the app can make, in one place.

The planner, the style scout, the idea room, the timed-instruction reader, the renderer and the tests all read this
list, so adding a line here and drawing it in fx.py or overlay/src is all it takes to teach the whole team something new.

mood: any, loud (skipped for calm brands) or calm.   mask: needs a clean cut-out of the main subject.
more: how many extra shots it plays with.            big: a showpiece, used a few times in a reel at most.
"""

EFFECTS = {
    "none": dict(name="Plain shot, gentle float", help="the shot as filmed, with a very small hand-held float so it never looks frozen"),
    "slow_zoom_in": dict(name="Slow push in", help="eased push towards the subject", words=r"slow(?:ly)? (?:zoom|push)(?! ?out)"),
    "slow_zoom_out": dict(name="Slow pull out", help="eased pull away that shows the whole scene", words=r"zoom(?:s|ing)? out|pull out"),
    "punch_in": dict(name="Impact punch in", help="quick zoom on a hit, with motion blur, overshoot, a short shake and a colour fringe", words=r"punch|quick zoom|(?<!slow )(?<!dolly )\bzoom\b(?! ?out)", sfx=("hit", 0, -17)),
    "beat_pulse": dict(name="Pulse on the beat", help="zoom, light and edge colour pulse on every beat, stronger on the first beat of the bar", words=r"pulse"),
    "pan_left": dict(name="Glide left", help="camera glides left with a slight lean", words=r"pan left|glide left"),
    "pan_right": dict(name="Glide right", help="camera glides right with a slight lean", words=r"pan right|glide right"),
    "bw": dict(name="Film black and white", help="rich film black and white with grain", words=r"black (?:and|&) white|b&w|\bbw\b|monochrome"),
    "bw_to_colour": dict(name="Colour spreads from the subject", help="starts black and white, then colour spreads out from the subject", words=r"(?:black and white|b&w|bw) to colou?r|colou?r spread", min=1.1),
    "cutout_pop": dict(name="Cut-out pop", help="cuts the main person or thing out and pops it forward as a sticker over a moving brand design", mask=True, big=True, min=0.9, max=4.0, sfx=("pop", 0.12, -15),
                       words=r"cut ?(?:her|him|it|them|the \w+)? ?out(?! with)|crop (?:her|him|just)|pop\b|remove (?:the )?background"),
    "blur_bg": dict(name="Floating frame", help="shows a whole wide shot as a floating rounded frame over a soft moving background", words=r"blur(?:red)? background|floating frame"),
    "before_after": dict(name="Before and after slider", help="a slider with a handle moves from the before shot to the after shot", more=(1, 1), big=True, min=1.1, sfx=("whoosh", 0.3, -18), words=r"before.{0,6}after"),
    # ---- added 31 Dec 2026 ----
    "speed_ramp": dict(name="Speed ramp", help="rushes with real motion blur, then drops into smooth slow motion on the key moment", big=True, min=1.0, sfx=("reverse", -0.1, -17), words=r"speed ?ramp|velocity|ramp"),
    "text_behind": dict(name="Text behind the person", help="one or two huge words stand behind the subject; needs \"text\"", mask=True, big=True, min=1.0, max=4.5, sfx=("bass", 0.05, -17), words=r"(?:text|words?|letters?) behind", fallback="focus"),
    "freeze": dict(name="Freeze and outline", help="the picture stops, the background loses colour and a line draws itself around the subject", mask=True, big=True, min=1.3, max=4.0, sfx=("shutter", 0.45, -13), words=r"freeze|pause the (?:frame|picture)"),
    "parallax": dict(name="3D depth move", help="subject and background move apart as if the picture has real depth; best on photos and still shots", mask=True, min=1.0, words=r"parallax|3d (?:photo|depth|move)", fallback="slow_zoom_in"),
    "dolly_zoom": dict(name="Dolly zoom", help="the subject stays the same size while the background rushes, the film 'vertigo' shot", mask=True, big=True, min=1.0, max=4.0, mood="loud", sfx=("riser", -0.6, -20), words=r"dolly|vertigo", fallback="punch_in"),
    "focus": dict(name="Lens focus", help="the background melts into soft lens blur and the subject stays sharp and bright", mask=True, min=0.9, words=r"(?:lens|portrait|background) (?:focus|blur)|bokeh", fallback="slow_zoom_in"),
    "splash": dict(name="Colour pop", help="only the subject keeps its colour, everything else turns black and white", mask=True, min=0.9, words=r"colou?r (?:pop|splash)|only (?:her|him|it) in colou?r", fallback="bw_to_colour"),
    "neon": dict(name="Neon outline", help="a glowing line in the brand colour runs around the subject", mask=True, big=True, min=0.9, max=4.0, mood="loud", sfx=("glitch", 0.1, -21), words=r"neon|glow(?:ing)? (?:out)?line", fallback="glow"),
    "poster": dict(name="Print poster", help="the background turns into a two-colour dotted print in brand colours and the subject stays real", mask=True, big=True, min=0.9, max=4.0, sfx=("paper", 0.05, -16), words=r"poster|half ?tone|pop art", fallback="film"),
    "echo": dict(name="Motion trails", help="soft ghosts follow every movement; best when something moves fast", mood="loud", min=0.8, words=r"echo|trails?|ghost"),
    "glitch": dict(name="Glitch hit", help="two short digital tears on beats, with split colours; suits tech, gaming and bold offers", mood="loud", big=True, min=0.6, sfx=("glitch", 0, -17), words=r"glitch|rgb"),
    "shake": dict(name="Camera shake", help="the camera jolts on each strong beat and settles", mood="loud", min=0.6, sfx=("bass", 0, -17), words=r"shak(?:e|y)|jolt|earthquake"),
    "film": dict(name="Old film look", help="8 mm film: rounded gate, grain, dust, a slight weave and warm faded colour", min=0.9, words=r"old film|8 ?mm|super ?8|vintage|retro"),
    "glow": dict(name="Dream glow", help="bright parts bloom softly, with drifting gold dust; suits jewellery, weddings and food", mood="calm", min=0.9, sfx=("sparkle", 0.1, -22), words=r"dream|bloom|soft glow|gold dust"),
    "burst": dict(name="Beat burst", help="3 to 5 quick shots, one per half beat, with a small push on each", more=(2, 4), big=True, min=1.0, max=3.2, mood="loud", sfx=("click", 0, -15), words=r"burst|montage|quick cuts?|rapid"),
    "split": dict(name="Split screen", help="2 or 3 shots share the screen in panels that slide in one after another", more=(1, 2), big=True, min=1.2, sfx=("whoosh", -0.05, -18), words=r"split ?screen"),
    "collage": dict(name="Photo wall", help="4 shots land on the screen like printed photos, one per beat", more=(2, 3), big=True, min=1.6, max=4.5, sfx=("shutter", 0.02, -16), words=r"collage|photo wall|polaroid"),
    "card_3d": dict(name="3D floating card", help="the shot becomes a glossy card that turns in space over a soft background", min=1.0, words=r"3d card|floating card|tilt"),
    "loupe": dict(name="Magnifier", help="a lens glides in and enlarges the detail that matters", big=True, min=1.3, sfx=("pop", 0.2, -18), words=r"magnif|loupe|close.?up circle"),
}

TRANSITIONS = {
    "cut": dict(name="Settle cut", help="straight cut; the new shot settles in with a tiny push", pre=0, post=0),
    "whip": dict(name="Whip pan", help="fast swing with real motion blur, in four directions", pre=0.17, post=0.23, sfx=("whoosh", -0.3, -15)),
    "zoom": dict(name="Zoom through", help="flies through one shot into the next", pre=0.17, post=0.25, sfx=("whoosh", -0.28, -16)),
    "flash": dict(name="Exposure flash", help="the picture over-exposes with a warm bloom", pre=0.1, post=0.27, sfx=("shutter", -0.05, -16)),
    "slide": dict(name="Push", help="the new shot pushes the old one away, with motion blur", pre=0.17, post=0.23, sfx=("whoosh", -0.28, -17)),
    "wipe": dict(name="Brand ribbon wipe", help="slanted ribbons in the brand colours sweep the new shot in", pre=0.2, post=0.27, sfx=("whoosh", -0.3, -16)),
    "fade": dict(name="Film dissolve", help="soft film dissolve that starts in the bright parts", pre=0.27, post=0.3, mood="calm"),
    # ---- added 31 Dec 2026 ----
    "spin": dict(name="Spin", help="the picture rolls fast into the next shot", pre=0.17, post=0.25, mood="loud", sfx=("whoosh", -0.3, -15)),
    "dive": dict(name="Dive in", help="the camera dives into the subject and the next shot opens from that point", pre=0.23, post=0.23, sfx=("reverse", -0.45, -16)),
    "mask": dict(name="Shape reveal", help="the next shot appears inside the outline of the person or product, which grows to fill the screen", pre=0.33, post=0.2, mask=True, sfx=("whoosh", -0.3, -16), fallback="dive"),
    "tear": dict(name="Paper tear", help="the picture tears in half like paper", pre=0.17, post=0.4, sfx=("paper", -0.12, -13)),
    "leak": dict(name="Light leak", help="warm film light floods the frame and the next shot appears in it", pre=0.27, post=0.37, mood="calm", sfx=("sparkle", -0.1, -21)),
    "glitch": dict(name="Glitch", help="a quarter second of split colour and torn blocks", pre=0.13, post=0.13, mood="loud", sfx=("glitch", -0.12, -16)),
    "iris": dict(name="Circle reveal", help="a circle with brand-colour rings opens from the subject", pre=0.13, post=0.33, sfx=("pop", -0.08, -15)),
    "blur": dict(name="Focus pull", help="the lens loses focus and finds the next shot", pre=0.23, post=0.27, mood="calm"),
    "jolt": dict(name="Shake cut", help="a hard shake hides the cut", pre=0.1, post=0.27, mood="loud", sfx=("bass", -0.02, -15)),
    "blinds": dict(name="Sliced slide", help="the shot splits into strips that slide away one after another", pre=0.17, post=0.33, sfx=("whoosh", -0.25, -16)),
    "liquid": dict(name="Liquid", help="the next shot flows in like ink with a coloured edge", pre=0.17, post=0.37, sfx=("whoosh", -0.2, -18)),
    "cube": dict(name="3D cube turn", help="the screen turns like the side of a box", pre=0.2, post=0.27, sfx=("whoosh", -0.25, -16)),
    "stretch": dict(name="Pixel stretch", help="the edge of the picture stretches out into colour lines and snaps into the next shot", pre=0.2, post=0.23, mood="loud", sfx=("reverse", -0.4, -17)),
}

CAPTIONS = {
    "pop": "words pop in one by one with a small tilt and a blur",
    "slide": "words rise from behind an invisible edge, one after another",
    "karaoke": "whole line shown, the spoken word lifts and fills with colour",
    "box": "line on a solid box that grows with the words",
    "clean": "quiet blur-in, for premium brands",
    "marker": "a coloured marker block jumps from word to word as they are spoken",
    "stack": "very big stacked words, the key word twice as large",
    "glow": "words light up with a soft glow as they are spoken",
    "type": "typed letter by letter with a cursor",
}

OVERLAYS = {
    "keyword": dict(name="Key word", help="one strong word slams in", h=260, sfx="hit"),
    "badge": dict(name="Offer badge", help="spinning seal for a price, discount or deadline; numbers count up", h=320, sfx="cash"),
    "label": dict(name="Label", help="small information strip", h=130, sfx="click"),
    "sticker": dict(name="Image", help="a see-through picture lands like a sticker", h=380, sfx="pop"),
    # ---- added 31 Dec 2026 ----
    "counter": dict(name="Counting number", help="a huge number counts up to a real price or figure; put the unit or a few words in sub", h=300, sfx="tick"),
    "kinetic": dict(name="Full-screen moving words", help="the spoken words fill the whole screen in time with the voice for 1.5 to 3 s; no text needed", h=700, sfx="bass"),
    "callout": dict(name="Pointer that follows", help="a dot, a line and a short label stick to the subject and move with it", h=130, sfx="click"),
    "glass": dict(name="Glass list", help="frosted card with 2 to 4 ticked points, separated by | in text; title in sub", h=420, sfx="pop"),
    "ribbon": dict(name="Running ribbon", help="two crossed brand ribbons with repeating words", h=300, sfx="whoosh"),
    "stamp": dict(name="Ink stamp", help="a rubber stamp hits the screen; 1 to 3 words such as a guarantee", h=300, sfx="hit"),
    "search": dict(name="Search bar", help="a search box types the customer's question", h=170, sfx="type"),
}

HOOKS = {"plate": "colour plate on the key word", "stack": "lines of very different sizes, stacked tight", "tape": "each line on its own tilted tape", "outline": "outlined words that fill with colour", "mixed": "bold letters mixed with an elegant italic key word"}
ENDS = {"classic": "centred card with contact rows", "split": "softly blurred last picture with a brand colour panel below", "bold": "one huge call to action", "ticket": "a ticket with a cut edge"}
SOUNDS = ("whoosh", "riser", "pop", "click", "hit", "sparkle", "bass", "reverse", "glitch", "shutter", "paper", "cash", "tick", "type")

CALM = ("calm", "low", "soft", "slow")


def fits(item, energy):
    """Loud things stay out of calm brands."""
    return not (item.get("mood") == "loud" and str(energy).lower() in CALM)


def needs_mask(g, nxt=None):
    """Does this segment need a cut-out, for itself or for the way into the next one?"""
    return bool(EFFECTS.get(g["effect"], {}).get("mask")) or bool(nxt and TRANSITIONS.get(nxt["transition"], {}).get("mask"))


def help_text():
    row = lambda k, v: f"  {k}: {v['help']}" + (" [needs a clear person or object]" if v.get("mask") else "") + (f" [plays with {v['more'][0]} to {v['more'][1]} more shots]" if v.get("more") else "") + (" [loud]" if v.get("mood") == "loud" else "")
    return "\n".join(["What this app can really do.", "Effects on a shot:", *(row(k, v) for k, v in EFFECTS.items()), "Transitions:", *(row(k, v) for k, v in TRANSITIONS.items()),
                      "Text and graphics:", *(row(k, v) for k, v in OVERLAYS.items()), "Captions: " + "; ".join(f"{k} ({v})" for k, v in CAPTIONS.items()),
                      "Opening line designs: " + "; ".join(f"{k} ({v})" for k, v in HOOKS.items()), "Also festival decorations and an end card.",
                      "Sounds: " + ", ".join(SOUNDS) + "; music swells in gaps.", "Not possible: new camera angles, changing what people do or say, lip sync, 3D models."])
