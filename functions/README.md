# The AI option

The front page's "Let AI sketch one for you": a visitor types an idea and
gets a small adventure to open in the editor. This folder is the one piece
of the site that runs on a server, a Firebase Cloud Function named
`sketch`.

## What happens to an idea

1. The page sends the idea (400 characters at most) to the function.
2. The function counts the request against **today's cap of 30**, shared
   by all visitors. Past the cap it answers "come back tomorrow" and asks
   nobody anything. The count resets at midnight UTC.
3. It asks Claude for an adventure in a fixed form (`ai_sketch.py`).
4. It turns the answer into the editor's own game format and checks it
   with the editor's own rules: every exit, object and action must point
   at something real, it must fit both C64 engines, and the solution
   Claude gives is **played on the game engine and must win**.
5. A game that fails is sent back to Claude once with what was found. If
   it fails again, the visitor is told to try again and gets nothing.
6. The page keeps the adventure in the visitor's browser and offers it to
   the editor. Nothing about the visitor or the idea is stored on the
   server; the log records sizes and outcomes only.

| File | What it is |
| --- | --- |
| `ai_sketch.py` | the instructions to Claude, the form of its answer, and the checks |
| `service.py` | who may ask, the daily cap, and the messages a visitor sees |
| `main.py` | the Firebase side: the function, the key, the counter |
| `example_sketch.json` | the worked example Claude is shown (the Lighthouse sample) |

## What it costs, and what limits it

Each adventure is one request to Claude, or two when the first answer
fails its checks. The bill goes to whoever owns the Anthropic API key.

- `DAILY_CAP` in `service.py` is the limit on spending: 30 requests a day.
- `MODEL` and `EFFORT` in `ai_sketch.py` choose the model. A smaller model
  costs less per adventure.
- Set a monthly spend limit in the Anthropic Console as well. It is the
  backstop if anything here is wrong.

The function only answers browsers on the site's own addresses. That stops
other websites from using it, not a determined script; the cap is what
bounds the cost.

## Setting it up (once, by the project's owner)

It needs the Firebase project on the pay-as-you-go (Blaze) plan and an
Anthropic API key. The key is stored in Google Secret Manager as
`ANTHROPIC_API_KEY`. It is never in this repository, in GitHub, or in the
page.

In a terminal with Google's `gcloud` command, signed in as the project's
owner (`gcloud auth login`), from this repository's folder:

```sh
sh tools/setup_ai.sh
```

([Google Cloud Shell](https://console.cloud.google.com/?cloudshell=true)
has `gcloud` already signed in, if you would rather not install it.)

The script lists what it does at its top. After it, the next publish from
`main` puts the function online (the `Publish the AI option` job in
`.github/workflows/ci.yml`). Until then that job publishes nothing and the
front page says the option is not available.

To turn the option off again, delete the function in the Firebase console
(Functions), or delete the secret. The front page goes back to "not
available".

## Tests

```sh
python3 -m unittest tests.test_ai_sketch tests.test_ai_service tests.test_setup_ai
pip install -r functions/requirements.txt    # then also:
python3 -m unittest tests.test_ai_function
node web/test_ai.cjs                         # the card, in a browser
```

Claude, the database and Google's tools are stand-ins in all of them, so
they need no key and spend nothing. What they cannot show is the real
thing: a real answer from Claude, and the counter in the real database.
