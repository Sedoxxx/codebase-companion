## Current behavior

Requests constructs its default User-Agent as `python-requests/<version>`: `default_user_agent()` formats its default name with Requests’ imported `__version__`, and `default_headers()` places that value in the default headers mapping (`src/requests/utils.py:891-910`). This is Requests’ own default; the searched source has no other `User-Agent` assignment (`src/requests/utils.py:900-910`).

A `Session` initializes its headers from `default_headers()`, and the code documents these as headers sent on each request made from that session (`src/requests/sessions.py:390-394`). When preparing a request, it merges per-request headers with session headers, with the session headers supplied as defaults (`src/requests/sessions.py:483-493`). Thus a request-specific `User-Agent` can override the session value; header handling uses `CaseInsensitiveDict` (`src/requests/sessions.py:490-492`).

The default helper uses the Requests version, not a value obtained from urllib3: the construction is explicit in `utils.py` (`src/requests/utils.py:891-897`). The transport adapter/dependency could affect transmission, but the snapshot’s Requests source search shows no other `User-Agent` assignment (`src/requests/utils.py:900-910`); third-party transport internals are outside this snapshot.

## Relevant code

- `default_user_agent()` and `default_headers()` define the default value and headers (`src/requests/utils.py:891-910`).
- `Session.__init__()` initializes `self.headers` with those defaults (`src/requests/sessions.py:390-394`).
- `Session.prepare_request()` merges request headers with session headers before preparing the request (`src/requests/sessions.py:483-493`).
- Module-level `requests.request()` creates a new Session for each call, so configuring some other Session will not affect those calls (`src/requests/api.py:55-59`).

## Suggested change locations

For every request made through one session, set that session’s case-insensitive headers entry, for example `session.headers["User-Agent"] = "my-agent/1.0"`. Do this after creating the session and before its requests. This uses the existing session-wide header mechanism (`src/requests/sessions.py:390-394`) and its merge behavior (`src/requests/sessions.py:490-492`). A per-request `headers={"User-Agent": ...}` is instead appropriate for a one-off override, because request headers take precedence in the merge (`src/requests/sessions.py:490-493`).

If the intended change is to alter the library-wide default for newly created sessions, the corresponding source location is the `User-Agent` entry in `default_headers()` (`src/requests/utils.py:900-910`), not a transport-level setting.

## Open questions and limits

The ticket’s phrase “change it” could mean changing one application session (the usage above) or changing Requests’ default for all sessions; those are distinct scopes. The snapshot supports the session-level approach directly, while a library-wide default change would modify the default-header implementation. External transport behavior beyond Requests’ source is not established here.
