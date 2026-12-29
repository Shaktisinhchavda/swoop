"""Follow-ups, and telling finished from unfinished. Synthetic screens, nothing is clicked.

    uv run python scripts/eval_context.py [model]

The first part of each list was used to write the prompts; the part after NEW was not.
"""
import sys
import time

from eval_planner import (BLUETOOTH, BLUETOOTH2, CALC2, COMPOSE2, EXPLORER, FILEMENU, MAIL, NOTEPAD, SETTINGS, SHOP, SPOTIFY, SPOTIFY2, screen)

from swoop import planner as P

NEW = None
FOLLOW = [  # earlier, new, words that must be there, words that must not
    (["open youtube", "open the video that is best of ohan bhatra"], "not ohan bhatra, rohan mehta", ["rohan mehta", "best of"], ["ohan bhatra"]),
    (["open youtube", "search for lofi beats"], "play that on spotify instead", ["lofi", "spotify"], []),
    (["play daft punk on spotify"], "no i meant miles davis", ["miles davis", "spotify"], ["daft"]),
    (["search for flights to goa on google"], "what about mumbai", ["mumbai", "flights"], ["goa"]),
    (["open the mail from asha"], "forward it to priya", ["forward", "asha", "priya"], []),
    (["open spotify"], "open settings", ["settings"], []),
    (["set the volume to 40 percent"], "make it 60", ["60", "volume"], ["40"]),
    (["open whatsapp", "open the chat with mom"], "tell her i will be late", ["mom", "late"], []),
    (["search for running shoes on amazon"], "sort them by price", ["price", "sort"], []),
    NEW,
    (["open the report folder"], "rename it to final", ["report", "final"], []),
    (["message rahul that the meeting is at 5"], "sorry, at 6", ["rahul", "6"], ["at 5"]),
    (["play the trailer of dune on youtube"], "now the second part", ["dune", "second"], []),
    (["what is the price of the city walker (answer: It costs 2,499.)"], "add it to the cart", ["city walker", "cart"], []),
    (["open github", "search for whisper"], "go to the one from openai", ["whisper", "openai"], []),
    (["write an email to nita about the invoice"], "make it more formal", ["formal"], []),
    (["turn on bluetooth"], "turn it off again", ["bluetooth", "off"], [" on "]),
    (["search for hotels in udaipur"], "cheaper than 3000", ["udaipur", "3000"], []),
    (["open chrome"], "close notepad", ["close", "notepad"], ["chrome"]),
]
YT = screen("msedge", "YouTube - Microsoft Edge", ["field|Search", "link|Home", "link|Shorts", "link|Mix - American Authors - Best Day Of My Life"], ["American Authors", "Recommended"])
YTR = screen("msedge", "rohan mehta - YouTube - Microsoft Edge", ["field|Search|rohan mehta", "link|Best of Rohan Mehta 14 minutes", "link|Rohan Mehta live"], ["Best of Rohan Mehta", "2.1M views"])
YTV = screen("msedge", "Best of Rohan Mehta - YouTube - Microsoft Edge", ["field|Search|rohan mehta", "button|Pause (k)", "button|Mute (m)", "button|Like"], ["Best of Rohan Mehta", "2.1M views"])
YTW = screen("msedge", "American Authors - Best Day Of My Life - YouTube - Microsoft Edge", ["field|Search", "button|Pause (k)", "button|Mute (m)"], ["American Authors - Best Day Of My Life"])
SP3 = screen("spotify", "Daft Punk - One More Time", ["button|Pause", "field|What do you want to play?|daft punk", "link|Get Lucky"], ["One More Time", "Daft Punk"])
NP = screen("notepad", "*hello mom - Notepad", ["menuitem|File", "field|Text editor|hello mom|focus"])
NPS = screen("notepad", "hello mom.txt - Notepad", ["menuitem|File", "field|Text editor|hello mom|focus"])
SENT = screen("olk", "Inbox - Outlook", ["button|New mail", "item|Asha Rao, Lunch"], ["Message sent"])
CART = screen("brave", "Shoes - Shop - Brave", ["field|Search products", "link|City Walker", "button|Add to cart", "link|Cart (1)"], ["City Walker added to your cart"])
SORTED = screen("brave", "Shoes - Shop - Brave", ["field|Search products", "combobox|Sort by|Price: low to high", "link|City Walker", "link|Trail Runner"], ["City Walker", "₹2,499", "Trail Runner", "₹4,999"])
DARK = screen("systemsettings", "Settings", ["item|Personalization|selected", "combobox|Choose your mode|Dark"], ["Colors", "Choose your mode"])
LIGHT = screen("systemsettings", "Settings", ["item|Personalization|selected", "combobox|Choose your mode|Light"], ["Colors", "Choose your mode"])
READ = screen("olk", "Your build failed - Outlook", ["button|Reply", "button|Archive"], ["GitHub", "Your build failed", "Run 8812 did not pass."])
FINISHED = [
    (YT, "open the video that is best of rohan mehta", ["clicked Home"], False), (YTR, "open the video that is best of rohan mehta", ['searched "rohan mehta" in Search'], False),
    (YTV, "open the video that is best of rohan mehta", ['searched "rohan mehta" in Search', "clicked Best of Rohan Mehta 14 minutes"], True),
    (YTW, "open the video that is best of rohan mehta", ["clicked Mix - American Authors - Best Day Of My Life"], False),
    (SPOTIFY2, "play some daft punk", ['searched "daft punk" in What do you want to play?'], False), (SP3, "play some daft punk", ['searched "daft punk"', "clicked Play Daft Punk"], True),
    (NP, "write hello mom and save it", ['wrote "hello mom"'], False), (NPS, "write hello mom and save it", ['wrote "hello mom"', "pressed ctrl+s", "clicked Save"], True),
    (BLUETOOTH, "turn on bluetooth", ["clicked Bluetooth & devices"], False), (BLUETOOTH2, "turn on bluetooth", ["clicked Bluetooth & devices", "clicked Bluetooth"], True),
    (COMPOSE2, "email asha@example.com with the subject budget", ["clicked New mail", 'typed "asha@example.com" in To'], False),
    (SENT, "email asha about lunch", ["clicked New mail", "typed asha in To", "clicked Send"], True), (CALC2, "work out 7 times 8", ['wrote "7*8="'], True),
    (SETTINGS, "change my wallpaper", ["opened settings"], False),
    NEW,
    (CART, "add the city walker to my cart", ["clicked Add to cart"], True), (SHOP, "add the city walker to my cart", ["scrolled down"], False),
    (SORTED, "sort these by price", ["clicked Sort by", "clicked Price: low to high"], True), (SHOP, "sort these by price", ["clicked Sort by"], False),
    (DARK, "turn on dark mode", ["clicked Personalization", "clicked Colors", "clicked Dark"], True), (LIGHT, "turn on dark mode", ["clicked Personalization", "clicked Colors"], False),
    (READ, "open the mail from github", ["clicked GitHub, Your build failed, 8:40"], True), (MAIL, "archive the mail from github", ["clicked GitHub, Your build failed, 8:40"], False),
    (EXPLORER, "delete setup.exe", ["clicked setup.exe"], False), (FILEMENU, "print this", ["clicked File"], False), (SPOTIFY, "turn on shuffle", ["clicked Browse"], False),
    (NOTEPAD, "write a haiku about rain", ["clicked Edit"], False),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = P.Planner(sys.argv[1] if len(sys.argv) > 1 else "qwen3-vl:4b-instruct", keep="5m")
    p.warm(NOTEPAD)
    for name, cases, judge in (
            ("follow-ups", FOLLOW, lambda c: (lambda g: (all(w in g.lower() for w in c[2]) and not any(b in g.lower() for b in c[3]), f"{c[1]!r} -> {g!r}"))(p.resolve(c[1], [f'"{h}"' for h in c[0]]))),
            ("finished", FINISHED, lambda c: (lambda g: (g[0] == c[3], f"{c[1]!r} should be {c[3]}: {g}"))(p.check(c[1], c[0], c[2])))):
        tally, new, times, end = {False: [0, 0], True: [0, 0]}, False, [], time.time() + 32
        for c in cases:
            if c is None:
                new = True
                continue
            if time.time() > end:
                print("  out of time")
                break
            t = time.time()
            ok, said = judge(c)
            times.append(time.time() - t)
            tally[new][0] += ok
            tally[new][1] += 1
            if not ok:
                print("  miss ", said)
        print(f"{name}: {tally[False][0]}/{tally[False][1]} known, {tally[True][0]}/{tally[True][1]} new, median {sorted(times)[len(times) // 2]:.2f} s")


if __name__ == "__main__":
    main()
