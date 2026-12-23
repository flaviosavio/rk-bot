[![githalytics.com alpha](https://cruel-carlota.pagodabox.com/1ac50612628a679355f6ebd27b47598a "githalytics.com")](http://githalytics.com/csprajeeth/rk-bot)
rk-bot
======

Bot for renaissance kingdoms !

You can find its older brother at https://github.com/csprajeeth/nk-Conqueror

Wiki : https://github.com/csprajeeth/rk-bot/wiki <br/>
Forums : http://nkbot.freeforums.net <br/>
Video : http://www.youtube.com/watch?v=CPmkKQg2pnw <br/>
User manual : https://github.com/csprajeeth/nk-Conqueror/wiki/User-Manual <br/>
Installation + Intro  : https://github.com/csprajeeth/nk-Conqueror/wiki/Welcome <br/>

Download : https://github.com/csprajeeth/rk-bot/archive/master.zip

Python 3
--------

The bot runs on Python 3 and needs Beautiful Soup:

    pip install -r requirements.txt

A script that uses the bot must create the opener from `urllib.request`:

```python
import sys
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, build_opener

from character import Character

br = build_opener(HTTPCookieProcessor(CookieJar()))
char = Character("name", "password", br, sys.stdout)
```

Older scripts need two changes: the `resource` module is now called `resources`,
because Python has a standard module with the same name, and the form data passed to
`char.visit()` must be created with `encode_form()` from the `webpage` module.

The tests use simulated pages and never contact the game:

    python3 -m unittest discover -s tests
