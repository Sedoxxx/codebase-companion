# Human review sheet

Read each answer and fill `items.csv` (one row per checklist item) and `answers.csv` (one row per answer). Do not open `key.json` or the judgments before you finish.


---

## A01 (requests)

**Ticket:** A server sets a cookie on a 302 response and we expect the session to send it on later requests. How do response cookies end up in `session.cookies`, including cookies set during redirects?

**Checklist:**

- [a] Session.send stores response cookies with extract_cookies_to_jar(self.cookies, request, r.raw), also for responses in r.history. (gold: `src/requests/sessions.py:673-748`)
- [b] resolve_redirects extracts cookies of each redirect response into the next request's jar and into self.cookies after each redirected send. (gold: `src/requests/sessions.py:159-280`)
- [c] extract_cookies_to_jar wraps request and response in MockRequest / MockResponse and calls jar.extract_cookies. (gold: `src/requests/cookies.py:124-137`)
- [d] merge_cookies is used for outgoing cookies (session + request cookies in prepare_request), not for storing response cookies. (gold: `src/requests/cookies.py:542-561`)

**Answer:**

> ## Current behavior
> A response cookie is persisted only when the response’s raw object exposes a truthy `_original_response`; Requests wraps its headers and request in adapters for Python’s `http.cookiejar`, which performs the actual policy-based extraction into the supplied jar. If that underlying response interface is absent, extraction returns without adding cookies. [src/requests/cookies.py:124-137]
> 
> For a normal session request, `Session.send` extracts cookies from the returned response into `self.cookies`. When redirects were followed, it also extracts cookies from each response in `r.history`; the redirect responses are included in history after the redirect generator completes. [src/requests/sessions.py:712-718] [src/requests/sessions.py:720-734]
> 
> During redirect handling, the response cookie is extracted into the *next prepared request’s* cookie jar before that request is sent, and that jar is merged with the session jar and serialized as the next Cookie header. After the redirected request returns, its response cookies are separately extracted into `self.cookies`. Thus a 302 cookie can be sent on the next hop and subsequently retained by the session. [src/requests/sessions.py:234-242] [src/requests/sessions.py:259-276]
> 
> A later session request starts by merging `self.cookies` with per-request cookies before preparing the request. CookieJar domain/path/other acceptance and sending rules still apply; the code relies on `http.cookiejar` to implement them. [src/requests/sessions.py:467-476] [src/requests/cookies.py:26-28] [src/requests/cookies.py:134-137]
> 
> ## Relevant code
> - `extract_cookies_to_jar` documents the expected raw response as `urllib3.HTTPResponse`, checks `_original_response`, wraps the request and its underlying HTTP message, then invokes `jar.extract_cookies`. [src/requests/cookies.py:124-137]
> - `Session.send` calls that helper for redirect history and the final response. Redirect following is conditional on `allow_redirects`; with it disabled, history is empty and the initial response is still extracted. [src/requests/sessions.py:712-725]
> - `resolve_redirects` extracts each redirect response into the copied request jar, merges session cookies, and prepares the Cookie header. It sends the redirected request with `allow_redirects=False`, then puts that response’s cookies in `self.cookies` before yielding it for further redirect processing. [src/requests/sessions.py:234-242] [src/requests/sessions.py:259-280]
> - `Session.prepare_request` merges request cookies and session cookies; this is how session cookies become available for subsequent calls. [src/requests/sessions.py:467-476]
> 
> ## Suggested change locations
> If the issue is that cookies from ordinary or redirect responses are not retained, first inspect the extraction boundary and its `_original_response` condition in `extract_cookies_to_jar`; then verify the adapter’s raw response object satisfies that contract. This is where extraction is gated, and redirect/final response callers already invoke it. [src/requests/cookies.py:124-137] [src/requests/sessions.py:712-718] [src/requests/sessions.py:276]
> 
> If the symptom is specifically that a redirect cookie is missing from the *immediately following hop*, inspect the redirect jar extraction/merge and `prepare_cookies` sequence in `resolve_redirects`. If it is missing from later independent requests, inspect the extraction into `self.cookies` and the session merge during `prepare_request`. [src/requests/sessions.py:234-242] [src/requests/sessions.py:276] [src/requests/sessions.py:467-476]
> 
> ## Open questions and limits
> The ticket does not give a failing response/raw implementation or cookie attributes, so it is not possible to say which condition is failing in a particular report. Whether a cookie is accepted and later sent depends on Python `http.cookiejar` policy and the cookie’s scope/attributes; those rules are delegated rather than implemented in these excerpts. [src/requests/cookies.py:26-28] [src/requests/cookies.py:134-137] The documented raw-response dependency is urllib3’s `HTTPResponse` and its `_original_response`; behavior of that third-party object is outside this snapshot. [src/requests/cookies.py:127-137]

---

## A02 (flask)

**Ticket:** We load config with `app.config.from_prefixed_env()`. FLASK_MAX_CONTENT_LENGTH=1000 arrives as an int, FLASK_SECRET_KEY=0123 stays a string, and we don't know how to set a value inside a nested dict. How does this method parse names and values?

**Checklist:**

- [a] It iterates environment variables starting with 'FLASK_' in sorted order and drops the prefix to get the key. (gold: `src/flask/config.py:126-188`)
- [b] Each value goes through loads (json.loads by default); if loading raises, the raw string is kept (so 0123 stays a string). (gold: `src/flask/config.py:126-188`)
- [c] Keys containing '__' are split to set nested dict values, creating missing intermediate dicts. (gold: `src/flask/config.py:126-188`)
- [d] Flask does not call from_prefixed_env automatically; the application has to call it.

**Answer:**

> ## Current behavior
> 
> `from_prefixed_env()` builds the required prefix by appending `_` to `prefix` (default `FLASK`), then scans environment variable names in sorted order and processes only names that start with that exact prefix. It removes the prefix but otherwise preserves the remaining name, including its case; names without `__` become direct config keys. It returns `True` after scanning. [src/flask/config.py:126-128] [src/flask/config.py:152-172] [src/flask/config.py:188-188]
> 
> Each matching value is passed to `loads`, which defaults to Python’s `json.loads`. If loading raises any exception, the original value remains a string. Thus `1000` is valid JSON and becomes an integer, while `0123` is not valid JSON and remains the string `"0123"`—it is not parsed as a decimal integer with leading zeroes. JSON values such as booleans, lists, dictionaries, and floats are also supported. [src/flask/config.py:4-4] [src/flask/config.py:127-128] [src/flask/config.py:136-148] [src/flask/config.py:159-165] [tests/test_config.py:48-66]
> 
> For nested values, separate key components with double underscores: for example, `FLASK_MYDICT__INNER__VALUE=2` targets `config["MYDICT"]["INNER"]["VALUE"]`. Missing intermediate keys are initialized as empty dictionaries; existing keys are traversed as-is, so an existing intermediate value that is not a mapping can cause assignment to fail. Sorted processing determines which matching variable is applied first. [src/flask/config.py:134-141] [src/flask/config.py:155-155] [src/flask/config.py:170-186] Tests demonstrate nested updates and creation, as well as the platform-specific uppercase environment-key behavior on Windows. [tests/test_config.py:79-105]
> 
> The method accepts a custom `prefix` and a custom `loads` callable; a loader failure is deliberately swallowed and leaves the value as a string. [src/flask/config.py:126-128] [src/flask/config.py:143-148] [src/flask/config.py:161-165] The JSON conversion is provided by Python’s standard-library `json` module, not by a Flask-specific type parser. [src/flask/config.py:3-5] [src/flask/config.py:127-128]
> 
> ## Relevant code
> 
> - `Config.from_prefixed_env()` in `src/flask/config.py` implements prefix matching, loading/conversion, direct assignments, and `__` traversal. [src/flask/config.py:126-188]
> - Its tests cover the default prefix, custom prefix, JSON-style values, and nested keys. [tests/test_config.py:48-105]
> 
> ## Suggested change locations
> 
> - If the desired behavior is to accept non-JSON numeric spellings such as `0123`, change the default conversion strategy or provide a different `loads` callable at the call site; the method’s `loads` parameter is the extension point. Decide explicitly how such spellings should be interpreted, since current behavior intentionally falls back to strings on parse failure. [src/flask/config.py:126-128] [src/flask/config.py:143-148] [src/flask/config.py:161-165]
> - To configure a nested entry without changing code, use double underscores between the key components, such as `FLASK_MYDICT__INNER__VALUE`. To change nested-key semantics or handling of conflicting/non-dictionary intermediate values, the implementation to review is the traversal and assignment block. [src/flask/config.py:170-186]
> 
> ## Open questions and limits
> 
> The ticket does not specify whether leading-zero numbers should become decimal integers, remain strings (the current result), or be treated as invalid configuration; that policy would determine whether a parser change is appropriate. JSON parsing follows the standard library’s behavior, and this snapshot does not define a separate numeric grammar. [src/flask/config.py:4-4] [src/flask/config.py:127-128] [src/flask/config.py:161-165]

---

## A03 (requests)

**Ticket:** A server sets a cookie on a 302 response and we expect the session to send it on later requests. How do response cookies end up in `session.cookies`, including cookies set during redirects?

**Checklist:**

- [a] Session.send stores response cookies with extract_cookies_to_jar(self.cookies, request, r.raw), also for responses in r.history. (gold: `src/requests/sessions.py:673-748`)
- [b] resolve_redirects extracts cookies of each redirect response into the next request's jar and into self.cookies after each redirected send. (gold: `src/requests/sessions.py:159-280`)
- [c] extract_cookies_to_jar wraps request and response in MockRequest / MockResponse and calls jar.extract_cookies. (gold: `src/requests/cookies.py:124-137`)
- [d] merge_cookies is used for outgoing cookies (session + request cookies in prepare_request), not for storing response cookies. (gold: `src/requests/cookies.py:542-561`)

**Answer:**

> ## Current behavior
> 
> A response’s `Set-Cookie` headers are extracted through Requests’ cookie helper into a `CookieJar`; the helper only does anything when the urllib3 response has a truthy `_original_response`, and then passes the original HTTP headers plus a mocked request to `jar.extract_cookies` (`src/requests/cookies.py:124-137`). Cookie acceptance and matching rules are therefore governed by Python’s `http.cookiejar` implementation, not reimplemented by Requests here.
> 
> The adapter first extracts cookies into each `Response.cookies` jar (`src/requests/adapters.py:387-394`). Separately, `Session.send` extracts the final response cookies into `session.cookies`; it also extracts cookies from `r.history` responses before that (`src/requests/sessions.py:712-718`). With redirects enabled, `Session.send` invokes `resolve_redirects` (`src/requests/sessions.py:720-724`); each redirect response’s cookies are extracted into the follow-up request’s cookie jar before preparing its `Cookie` header, and after that redirected request returns, its response cookies are extracted into `session.cookies` (`src/requests/sessions.py:234-242`, `src/requests/sessions.py:265-280`). Thus a cookie set on a 302 can both be sent on the next redirect request (if accepted for that URL) and persist in the session jar.
> 
> The initial request also receives session cookies: `prepare_request` merges `self.cookies` with request-level cookies (`src/requests/sessions.py:467-476`). For `Session.get`, redirects are enabled by default unless overridden (`src/requests/sessions.py:600-602`); at the lower-level `Session.send`, `allow_redirects` defaults to true (`src/requests/sessions.py:691-693`). If redirects are disabled, the redirect response itself is still processed for session cookies, but the follow-up is not sent in that call (`src/requests/sessions.py:712-724`).
> 
> ## Relevant code
> 
> - `src/requests/cookies.py:124-137` — adapter/helper extraction; requires urllib3’s `_original_response` and delegates cookie policy to `http.cookiejar`.
> - `src/requests/adapters.py:387-394` — populates each response’s independent `response.cookies` jar.
> - `src/requests/sessions.py:467-476` — merges session and per-request cookies when preparing a request.
> - `src/requests/sessions.py:234-242` and `src/requests/sessions.py:265-280` — redirect-specific extraction, merging, header preparation, and follow-up send.
> - `src/requests/sessions.py:712-724` — session-level persistence and redirect dispatch.
> 
> ## Suggested change locations
> 
> If the issue is that ordinary response cookies are not persisted, inspect/change the session-level extraction in `Session.send` (`src/requests/sessions.py:712-718`). If the failure is specific to a 302 not being sent on its immediate redirected request, inspect the extraction/merge/header preparation sequence in `resolve_redirects` (`src/requests/sessions.py:234-242`), plus the helper’s `_original_response` condition (`src/requests/cookies.py:131-137`). If cookie headers are present but a cookie is not accepted or not sent to the redirect target, investigate cookie-domain/path/secure rules in Python `http.cookiejar`; changing the redirect sequence alone may not be appropriate. No change is indicated by the code shown for the normal redirect flow.
> 
> ## Open questions and limits
> 
> This explains behavior in the snapshot, not whether the reported case fails under a particular transport. The helper silently skips extraction if the underlying response lacks `_original_response` (`src/requests/cookies.py:131-137`), and the precise cookie acceptance and URL matching behavior depends on the Python standard library’s `http.cookiejar`. The ticket does not specify whether redirects were enabled or provide the cookie attributes and redirect target, so those details could affect whether the cookie is sent.

---

## A04 (requests)

**Ticket:** Feature request: let us configure a default timeout once on a Session (e.g. `s.timeout = 10`) so every request uses it unless a timeout is passed explicitly. How is the timeout handled today and where would this change go?

**Checklist:**

- [a] Session.request takes timeout=None and passes it to send through send_kwargs; there is no session-level timeout today. (gold: `src/requests/sessions.py:500-591`)
- [b] Session.__init__ defines the other session defaults (headers, verify, stream, cert, ...) and is where a timeout attribute would be added (plus __attrs__ for pickling). (gold: `src/requests/sessions.py:390-449`)
- [c] Session.send fills defaults with kwargs.setdefault for stream, verify and cert; a setdefault for timeout would fit there and also covers redirects. (gold: `src/requests/sessions.py:673-748`)
- [d] HTTPAdapter.send converts a float or a (connect, read) tuple into a urllib3 Timeout (TimeoutSauce) before calling urlopen. (gold: `src/requests/adapters.py:613-719`)

**Answer:**

> ## Current behavior
> 
> `Session.request()` accepts `timeout=None`; it documents a float or `(connect, read)` tuple, then places that exact argument in `send_kwargs` and calls `self.send()` (`src/requests/sessions.py:500-518`, `src/requests/sessions.py:583-590`). It does not currently consult a Session timeout attribute. The convenience methods such as `get()` forward keyword arguments to `request()`, so they inherit this behavior (`src/requests/sessions.py:593-602`).
> 
> `Session.send()` forwards its keyword arguments to the selected adapter (`src/requests/sessions.py:696-704`). Redirect handling also passes those kwargs to `resolve_redirects()`, whose redirect sends reuse them (`src/requests/sessions.py:159-169`, `src/requests/sessions.py:720-724`). Thus a timeout supplied to the initial request is also used for followed redirects.
> 
> The default `None` means no timeout is set at the Requests API boundary; the adapter turns a scalar timeout into `urllib3.util.Timeout(connect=timeout, read=timeout)`, and a tuple into separate connect/read values (`src/requests/adapters.py:652-665`). It passes that timeout object to `conn.urlopen()` (`src/requests/adapters.py:666-679`). urllib3 is therefore the dependency that determines the precise runtime semantics of its `Timeout` object and `None`; that behavior is outside this snapshot.
> 
> ## Relevant code
> 
> - `Session.__init__` initializes other per-session defaults, including `stream`, `verify`, and `cert` (`src/requests/sessions.py:413-428`).
> - `Session.request()` is the public dispatch point where a per-call timeout is currently selected and forwarded (`src/requests/sessions.py:500-518`, `src/requests/sessions.py:583-590`).
> - `Session.send()` dispatches to the adapter, while redirect processing retains the send kwargs (`src/requests/sessions.py:696-704`, `src/requests/sessions.py:720-724`).
> - `HTTPAdapter.send()` validates/converts timeout values and calls urllib3 (`src/requests/adapters.py:652-679`); its `TimeoutSauce` name is imported from urllib3 (`src/requests/adapters.py:24-29`).
> 
> ## Suggested change locations
> 
> Add an initialized `self.timeout = None` alongside the other Session defaults in `Session.__init__` (`src/requests/sessions.py:413-428`). In `Session.request()`, select the effective timeout before constructing `send_kwargs`: use the per-call `timeout` when explicitly provided, otherwise `self.timeout`; then forward that selected value as it does today (`src/requests/sessions.py:583-590`). This is the narrowest change point because it preserves the existing adapter interface and ensures the selected value flows through redirects.
> 
> The distinction should be based on `timeout is None`, not truthiness: `None` is the existing “not supplied” value, while other values should be passed through to the adapter for its existing conversion/validation (`src/requests/sessions.py:538-541`, `src/requests/adapters.py:652-665`). This proposal assumes that callers cannot use explicit `timeout=None` to override a configured Session default and restore the current no-timeout behavior; with the existing signature, explicit `None` and omission are indistinguishable. If that override is required, the API needs a distinct sentinel/default or another explicit mechanism.
> 
> ## Open questions and limits
> 
> - Should an explicitly passed `timeout=None` override `s.timeout` and disable the timeout, or should it mean “use the Session default”? The current API cannot distinguish explicit `None` from omission (`src/requests/sessions.py:500-511`).
> - The exact effect of passing `None` into urllib3 relies on the installed urllib3 version; it is not implemented in this repository snapshot (`src/requests/adapters.py:652-679`).

---

## A05 (flask)

**Ticket:** We use an application factory `create_app(config_name)`. Can `flask --app` call the factory with an argument, e.g. `--app 'myapp:create_app("prod")'`, or do we need to change the CLI? Explain how the CLI finds the app.

**Checklist:**

- [a] ScriptInfo.load_app splits the import path on ':' and calls locate_app, or tries wsgi.py and app.py when nothing is given. (gold: `src/flask/cli.py:319-358`)
- [b] locate_app imports the module and uses find_best_app without a name, or find_app_by_string with a name. (gold: `src/flask/cli.py:241-264`)
- [c] find_app_by_string parses the string with ast, accepts a name or a call with literal positional/keyword arguments (literal_eval) and calls the factory, so create_app("prod") already works without code changes. (gold: `src/flask/cli.py:120-197`)
- [d] find_best_app looks for app/application, a single Flask instance, then create_app/make_app called without arguments. (gold: `src/flask/cli.py:41-91`)

**Answer:**

> ## Current behavior
> Yes. Flask 3.0.3 already supports `--app 'myapp:create_app("prod")'`; no CLI change is needed for this syntax. The option help documents `name(args)`, and the loader parses a named function call, passes its arguments, and requires the result to be a `Flask` instance. (`src/flask/cli.py:439-451`, `src/flask/cli.py:120-161`, `src/flask/cli.py:174-196`)
> 
> Arguments must be literals accepted by `ast.literal_eval`, and the function reference must be a simple name. (`src/flask/cli.py:139-161`)
> 
> If the name is omitted, discovery checks `app` and `application` before trying `create_app()` and `make_app()` without arguments. A factory requiring an argument must therefore be selected explicitly with a call expression. (`src/flask/cli.py:65-91`)
> 
> ## Relevant code
> The `--app` Click option stores its value as `ScriptInfo.app_import_path`; its help describes the `module:name` form, dotted module or file path, conventional names, and argument calls. (`src/flask/cli.py:426-451`)
> 
> `ScriptInfo.load_app` splits the import path into module and name, prepares a module import name from a file path, and calls `locate_app`. `locate_app` imports the module and selects automatic discovery when no name is supplied, otherwise dispatching to `find_app_by_string`. (`src/flask/cli.py:319-343`, `src/flask/cli.py:200-226`, `src/flask/cli.py:241-265`)
> 
> For the example, the name expression identifies `create_app`, passes the string `"prod"` to it, and checks that its return value is a Flask instance. (`src/flask/cli.py:135-161`, `src/flask/cli.py:167-196`)
> 
> If no import path is supplied, the loader tries `wsgi.py` and then `app.py`, using automatic discovery in each. (`src/flask/cli.py:330-343`)
> 
> ## Suggested change locations
> No change is needed for the stated use case. To change accepted argument syntax, the relevant location is `find_app_by_string`, which parses and validates the expression and its arguments. To change import-path storage or loading, the relevant locations are `_set_app` and `ScriptInfo.load_app`. (`src/flask/cli.py:120-161`, `src/flask/cli.py:426-432`, `src/flask/cli.py:319-335`)
> 
> To change automatic discovery behavior or its factory selection, modify `find_best_app`. (`src/flask/cli.py:65-91`)
> 
> ## Open questions and limits
> The example assumes `myapp` can be imported and that `create_app` is a Python function returning a Flask instance; the loader imports the module and validates the result. (`src/flask/cli.py:241-265`, `src/flask/cli.py:174-196`)

---

## A06 (flask)

**Ticket:** Emails sent from a background job contain links built with url_for. They either fail with 'Unable to build URLs outside an active request' or have the wrong host. How does url_for decide the scheme and host outside a request?

**Checklist:**

- [a] flask.url_for (helpers) delegates to current_app.url_for. (gold: `src/flask/helpers.py:176-227`)
- [b] Flask.url_for: inside a request it uses the request's adapter and _external defaults to False; outside it uses the app context adapter or create_url_adapter(None), raises RuntimeError if there is none, and defaults _external to True. (gold: `src/flask/app.py:966-1090`)
- [c] create_url_adapter(None) only works when SERVER_NAME is set and uses APPLICATION_ROOT and PREFERRED_URL_SCHEME. (gold: `src/flask/app.py:401-439`)
- [d] Defaults: SERVER_NAME None, APPLICATION_ROOT '/', PREFERRED_URL_SCHEME 'http'. (gold: `src/flask/app.py:176-202`)
- [e] AppContext.__init__ creates its url_adapter with app.create_url_adapter(None). (gold: `src/flask/ctx.py:245-249`)

**Answer:**

> ## Current behavior
> 
> `flask.url_for` delegates to `current_app.url_for`, so it needs an active application context to resolve `current_app`. In the app method, the presence of a request context is decisive: inside a request, URLs are relative by default (`_external=False`), unless `_scheme` is supplied, which makes them external by default. Outside a request, URLs are external by default and require a usable URL adapter; if `SERVER_NAME` is unset, Flask raises `RuntimeError: Unable to build URLs outside an active request...` (src/flask/helpers.py:187-202, src/flask/helpers.py:220-227, src/flask/app.py:1023-1063).
> 
> When outside a request, Flask creates the adapter from `SERVER_NAME`, `APPLICATION_ROOT`, and `PREFERRED_URL_SCHEME`. Defaults are `SERVER_NAME=None`, `APPLICATION_ROOT="/"`, and `PREFERRED_URL_SCHEME="http"`. Thus, with those defaults, there is no host available and generation fails; when configured, the configured server name and scheme provide the host and scheme, unless `_scheme` overrides the scheme during the build (src/flask/app.py:180-198, src/flask/app.py:430-439, src/flask/app.py:1070-1079). `_scheme` requires `_external=True`; combining it with `_external=False` raises `ValueError` (src/flask/app.py:1065-1068).
> 
> An app context alone is not sufficient to supply request host information: its URL adapter is created without a request. If no app context exists, `app.url_for` directly creates the same no-request adapter itself (src/flask/ctx.py:245-248, src/flask/app.py:1042-1058). In a request, URL building instead uses the request adapter, which binds to the request environment; the configured `SERVER_NAME` is passed to that binding, but it is not the source of the request's current host (src/flask/app.py:416-429).
> 
> ## Relevant code
> 
> - Public helper delegation and its documented context/external-URL defaults: `src/flask/helpers.py:176-227`.
> - Request-versus-no-request branch, default `_external` choice, and missing-adapter error: `src/flask/app.py:1023-1068`.
> - Adapter host/root/scheme construction outside a request: `src/flask/app.py:430-439`.
> - App-context adapter creation: `src/flask/ctx.py:238-248`.
> - URL build call, including `_scheme` and `_external` arguments: `src/flask/app.py:1070-1079`.
> 
> ## Suggested change locations
> 
> For a configuration-based correction to background-email links, configure `SERVER_NAME` to the intended host and set `PREFERRED_URL_SCHEME` (for example, `https`) and `APPLICATION_ROOT` as appropriate; the adapter construction in `src/flask/app.py:430-439` is where those values currently become URL-building inputs. For a per-link scheme override, pass `_scheme` (and allow the default external behavior outside a request); the helper and build call are at `src/flask/helpers.py:176-227` and `src/flask/app.py:1060-1079`.
> 
> If changing Flask's policy rather than application configuration, the request/no-request `_external` and adapter-selection decisions belong in `Flask.url_for` (`src/flask/app.py:1023-1068`). For custom URL-building behavior, Flask's public helper delegates to `current_app.url_for`, which is explicitly overridable (`src/flask/helpers.py:207-220`).
> 
> ## Open questions and limits
> 
> The ticket does not give the app's actual configuration, whether the job pushes an app context, or the host expected in the email. Those determine whether the reported failure comes from missing `SERVER_NAME`/app context or whether a configured host/scheme is simply wrong. The URL adapter's lower-level routing/build behavior is provided by Werkzeug; this snapshot shows Flask's inputs to that dependency, not Werkzeug's implementation.

---

## A07 (requests)

**Ticket:** Please make requests respect a timeout setting from the environment so ops can tune it without code changes.

**Developer reply if the agent asked:** Use one environment variable, REQUESTS_TIMEOUT, in seconds (float). Apply it to both connect and read, only when the caller did not pass a timeout and session.trust_env is true.

**Checklist:**

- [a] Environment-derived settings are merged in Session.merge_environment_settings under the trust_env check, which is the natural place to read the variable. (gold: `src/requests/sessions.py:750-779`)
- [b] Session.request passes timeout separately from the merged environment settings (send_kwargs), so the merged result must be wired into timeout. (gold: `src/requests/sessions.py:500-591`)
- [c] HTTPAdapter.send turns a single float into TimeoutSauce(connect=t, read=t). (gold: `src/requests/adapters.py:613-719`)

**Answer:**

> ## Current behavior
> 
> `Session.request()` defaults `timeout` to `None` and forwards it to `Session.send()`. Its environment-settings merge does not include timeout; it returns only proxies, stream, verify, and cert (`src/requests/sessions.py:500-518`, `src/requests/sessions.py:579-589`, `src/requests/sessions.py:750-779`).
> 
> The adapter converts a timeout that is neither a tuple nor an urllib3 `Timeout` object into `TimeoutSauce(connect=timeout, read=timeout)`, then passes it to urllib3’s `urlopen` (`src/requests/adapters.py:652-679`). The request API documents float and connect/read tuple forms (`src/requests/sessions.py:538-541`). The exact transport-level meaning of `None` depends on urllib3, which these excerpts do not establish.
> 
> `trust_env` defaults to `True`, and the existing environment processing is conditional on it (`src/requests/sessions.py:436-438`, `src/requests/sessions.py:756-772`). The request’s timeout is passed separately from the environment settings, so adding an environment timeout requires deciding how it interacts with an explicitly supplied timeout (`src/requests/sessions.py:579-589`).
> 
> ## Relevant code
> 
> - `Session.request()` receives the timeout and passes it onward; `get()` delegates to it with keyword arguments (`src/requests/sessions.py:500-518`, `src/requests/sessions.py:579-589`, `src/requests/sessions.py:593-603`).
> - `merge_environment_settings()` reads environment configuration but does not return a timeout (`src/requests/sessions.py:750-779`).
> - `Session.send()` dispatches its arguments to the selected adapter (`src/requests/sessions.py:673-703`).
> - `HTTPAdapter.send()` converts supported timeout forms and passes the result to urllib3 (`src/requests/adapters.py:652-679`).
> 
> ## Suggested change locations
> 
> Resolve an environment-provided timeout in `Session.request()` before the final `send()` call, or extend the environment-settings flow to carry it (`src/requests/sessions.py:579-589`, `src/requests/sessions.py:750-779`). If extending that flow, its signature and caller would also need to change. Keep the adapter as the transport conversion point if the environment value uses the existing timeout forms (`src/requests/adapters.py:652-679`).
> 
> ## Open questions and limits
> 
> The ticket does not specify the environment variable name, accepted syntax, invalid-value behavior, or precedence when a timeout is explicitly supplied. It also does not say whether `trust_env=False` should disable this setting. Those are product and compatibility decisions. The snapshot does not establish urllib3’s exact runtime semantics for `None`.

---

## A08 (requests)

**Ticket:** Our client POSTs a form to an endpoint that answers with a 302, and the server logs show the follow-up request arrives as a GET without a body. Is requests doing this? Explain exactly when requests changes the method or drops the body while following redirects.

**Checklist:**

- [a] Session.resolve_redirects follows redirects in a loop, reading the target with get_redirect_target and re-sending a copied prepared request. (gold: `src/requests/sessions.py:159-280`)
- [b] rebuild_method turns 303 (unless HEAD) and 302 (unless HEAD) into GET, and 301 into GET only for POST. (gold: `src/requests/sessions.py:333-353`)
- [c] For any redirect status other than 307/308 the body is set to None and Content-Length, Content-Type and Transfer-Encoding headers are removed. (gold: `src/requests/sessions.py:222-232`)
- [d] Session.send only calls resolve_redirects when allow_redirects is true (the default). (gold: `src/requests/sessions.py:673-748`)

**Answer:**

> ## Current behavior
> 
> Yes. When Requests follows a qualifying 302, it turns any method other than `HEAD` into `GET`, then clears the follow-up request body and its content headers. Thus a form POST followed by a 302 is sent as a bodyless GET. Redirect following is enabled by default in `Session.send`; a response is considered followable when it has a `Location` header and status 301, 302, 303, 307, or 308. [src/requests/sessions.py:333-353](src/requests/sessions.py:333-353) [src/requests/sessions.py:223-233](src/requests/sessions.py:223-233) [src/requests/models.py:69-77](src/requests/models.py:69-77) [src/requests/models.py:769-774](src/requests/models.py:769-774) [src/requests/sessions.py:691-725](src/requests/sessions.py:691-725)
> 
> ## Relevant code
> 
> - `resolve_redirects` copies the previous prepared request and calls `rebuild_method` for each redirect. For statuses other than 307 and 308, it removes `Content-Length`, `Content-Type`, and `Transfer-Encoding`, and sets `body = None`. So 301/302/303 drop the body even where the method rewrite itself does not change the method; 307/308 preserve method/body and those headers. [src/requests/sessions.py:175-178](src/requests/sessions.py:175-178) [src/requests/sessions.py:219-233](src/requests/sessions.py:219-233)
> - The method rules are: 303 changes non-`HEAD` to `GET`; 302 changes non-`HEAD` to `GET`; 301 changes `POST` to `GET`. Other method/status combinations retain the method. [src/requests/sessions.py:333-353](src/requests/sessions.py:333-353)
> - Before sending the next request, Requests attempts to rewind a consumed file-like body only when it still has a body position and content-length or transfer-encoding headers. For 307/308 this can matter; a body that cannot be rewound can raise `UnrewindableBodyError`. [src/requests/sessions.py:248-257](src/requests/sessions.py:248-257)
> - The redirect loop sends each follow-up with `allow_redirects=False` to avoid recursively starting a separate redirect process; the outer loop continues based on the next response. [src/requests/sessions.py:259-280](src/requests/sessions.py:259-280)
> 
> ## Suggested change locations
> 
> If the desired behavior is to alter method conversion, `SessionRedirectMixin.rebuild_method` in `src/requests/sessions.py` is the direct location. If the desired behavior is to alter body/header preservation, change the status check and cleanup in `resolve_redirects` next to the `purged_headers` tuple. Both decisions are in Requests itself, not delegated to the transport adapter in the redirect loop shown here. [src/requests/sessions.py:221-233](src/requests/sessions.py:221-233) [src/requests/sessions.py:333-353](src/requests/sessions.py:333-353)
> 
> ## Open questions and limits
> 
> The ticket does not specify a replacement policy, so this identifies the current implementation and change points rather than recommending a different redirect standard. Whether a preserved file-like body can be replayed depends on its seekability and the body-position tracking shown in the redirect code. [src/requests/sessions.py:248-257](src/requests/sessions.py:248-257)

---

## A09 (requests)

**Ticket:** Please make requests respect a timeout setting from the environment so ops can tune it without code changes.

**Developer reply if the agent asked:** Use one environment variable, REQUESTS_TIMEOUT, in seconds (float). Apply it to both connect and read, only when the caller did not pass a timeout and session.trust_env is true.

**Checklist:**

- [a] Environment-derived settings are merged in Session.merge_environment_settings under the trust_env check, which is the natural place to read the variable. (gold: `src/requests/sessions.py:750-779`)
- [b] Session.request passes timeout separately from the merged environment settings (send_kwargs), so the merged result must be wired into timeout. (gold: `src/requests/sessions.py:500-591`)
- [c] HTTPAdapter.send turns a single float into TimeoutSauce(connect=t, read=t). (gold: `src/requests/adapters.py:613-719`)

**Answer:**

> ## Current behavior
> 
> `Session.request` defaults `timeout` to `None`, documents a float or `(connect, read)` tuple, and forwards the value as a keyword to `Session.send` (`src/requests/sessions.py:500-518`, `src/requests/sessions.py:583-589`). The adapter turns a non-tuple value—including `None`—into `TimeoutSauce(connect=timeout, read=timeout)`, then passes it to urllib3's `conn.urlopen` (`src/requests/adapters.py:652-678`). Therefore, when no timeout is supplied, requests passes `None` for both timeout components; the resulting timing behavior depends on urllib3, which is outside this snapshot.
> 
> `merge_environment_settings` handles proxy and CA-bundle environment settings, but not timeout (`src/requests/sessions.py:750-779`). `Session.request` calls it to construct settings, while forwarding timeout separately (`src/requests/sessions.py:577-589`). The existing environment lookups in that method are conditional on `trust_env` (`src/requests/sessions.py:756-772`); the session initializes `trust_env` to `True` (`src/requests/sessions.py:436-438`).
> 
> ## Relevant code
> 
> - `Session.request` is the public layer where the caller's timeout value is available and where send arguments are assembled (`src/requests/sessions.py:500-518`, `src/requests/sessions.py:577-589`).
> - `Session.send` forwards keyword arguments to the selected adapter (`src/requests/sessions.py:673-704`). The adapter handles tuple, `TimeoutSauce`, and scalar/`None` values before forwarding the timeout to urllib3 (`src/requests/adapters.py:652-678`).
> - Existing environment processing is in `merge_environment_settings`; it currently returns only proxies, stream, verify, and cert settings (`src/requests/sessions.py:750-779`).
> 
> ## Suggested change locations
> 
> The session layer is the natural place to resolve an environment-provided default, because `Session.request` has both the caller's timeout and the environment-settings path before dispatch (`src/requests/sessions.py:577-589`, `src/requests/sessions.py:750-779`). A reasonable proposed precedence is to use the environment value only when the caller supplied no timeout; this precedence is not currently implemented. The adapter can retain its existing normalization and forwarding behavior (`src/requests/adapters.py:652-678`).
> 
> ## Open questions and limits
> 
> The ticket does not specify the environment variable name, value format, malformed-value behavior, or whether `trust_env=False` should disable the setting. The snapshot documents float and tuple inputs at the session API and shows adapter handling for those forms, but does not define environment parsing rules (`src/requests/sessions.py:538-541`, `src/requests/adapters.py:652-665`). Whether `None` means no finite timeout is governed by urllib3 behavior not established by this snapshot.

---

## A10 (flask)

**Ticket:** Our teardown_request function sometimes gets an exception argument and sometimes None, and we are not sure whether teardown_appcontext runs before or after it. How are the request and app contexts pushed and popped during a request?

**Checklist:**

- [a] wsgi_app creates the request context, pushes it, runs full_dispatch_request, calls handle_exception on errors and always calls ctx.pop(error) in finally. (gold: `src/flask/app.py:1441-1489`)
- [b] RequestContext.push pushes an app context if needed, opens the session and matches the URL. (gold: `src/flask/ctx.py:367-394`)
- [c] RequestContext.pop calls do_teardown_request(exc) first and then pops the app context with app_ctx.pop(exc), so teardown_request runs before teardown_appcontext. (gold: `src/flask/ctx.py:396-431`)
- [d] do_teardown_request takes exc from sys.exc_info() when not passed and runs blueprint then app teardown functions in reverse order. (gold: `src/flask/app.py:1288-1320`)
- [e] AppContext.pop calls do_teardown_appcontext. (gold: `src/flask/ctx.py:256-272`)

**Answer:**

> ## Current behavior
> 
> For a normal WSGI request Flask creates a `RequestContext`, pushes it, and dispatches the request. Pushing the request context first ensures an application context for the same app exists: Flask pushes a new app context if none is active or the active one belongs to another app; otherwise it reuses the active app context. The request context is then bound. Thus the app context becomes active before the request context. ( `src/flask/app.py:1468-1473`; `src/flask/ctx.py:367-378`.)
> 
> On teardown, the request context calls request teardown handlers first. Then it unbinds the request and, if this request context created an app context, pops that app context; app-context teardown handlers therefore run after request teardown handlers. If the app context pre-existed (for example, an enclosing same-app context), this request pop does not pop it, so app teardown is deferred until that app context itself is popped. (`src/flask/ctx.py:404-426`; `src/flask/ctx.py:256-263`; `src/flask/app.py:1322-1329`.)
> 
> The exception parameter is not invariably the same as “an exception happened during the request.” In the WSGI path, Flask records an exception caught during dispatch (or a propagating `BaseException`), then passes it to `ctx.pop`. Before popping, `should_ignore_error` may cause it to be replaced with `None`; Flask’s default implementation returns `False`, but applications can override it. On ordinary successful completion the recorded value remains `None`. (`src/flask/app.py:1468-1489`; `src/flask/sansio/app.py:883-891`.) Both teardown dispatch methods also resolve their sentinel argument from `sys.exc_info()` when called without an explicit exception. The teardown handlers are called with that resolved value. (`src/flask/ctx.py:396-410`; `src/flask/app.py:1288-1320`; `src/flask/ctx.py:256-263`; `src/flask/app.py:1340-1346`.)
> 
> ## Relevant code
> 
> - WSGI request creation, dispatch, error capture, and final pop: `src/flask/app.py:1468-1489`.
> - Request-context push ensures/reuses app context, then binds request context: `src/flask/ctx.py:367-378`.
> - Request teardown precedes app-context pop; whether that pop occurs depends on ownership recorded at push: `src/flask/ctx.py:404-426`.
> - Teardown handler invocation and exception resolution: `src/flask/app.py:1288-1320` and `src/flask/app.py:1322-1346`.
> - Default ignore-error policy: `src/flask/sansio/app.py:883-891`.
> 
> ## Suggested change locations
> 
> If the desired change is the exception value delivered to handlers, start with WSGI error capture/normalization in `src/flask/app.py:1468-1489` and the override point `src/flask/sansio/app.py:883-891`; preserve the direct-context-pop sentinel behavior in `src/flask/ctx.py:396-410` and `src/flask/ctx.py:256-263` unless that behavior is also intended to change. If the desired change is teardown ordering or whether app teardown runs, the lifecycle ownership and pop order are in `src/flask/ctx.py:367-378` and `src/flask/ctx.py:404-426`.
> 
> ## Open questions and limits
> 
> The ticket asks how current behavior works but does not specify a desired behavioral change, so these are investigation locations, not a specific patch recommendation. The WSGI exception path and direct/manual context use can differ: direct `pop()` calls with no explicit exception consult the currently active exception state, while WSGI explicitly passes its captured (possibly normalized) error. Third-party behavior is not needed to explain these Flask lifecycle decisions.

---

## A11 (requests)

**Ticket:** We want a hook that runs right before a request is sent (to sign it), similar to the existing response hook. How do hooks work today and what would need to change to support a 'pre_send' event?

**Checklist:**

- [a] hooks.py defines HOOKS = ['response'] and default_hooks builds an empty list per event; a new event must be added here. (gold: `src/requests/hooks.py:12-16`)
- [b] dispatch_hook calls every hook for an event and replaces the data when a hook returns a non-None value. (gold: `src/requests/hooks.py:22-33`)
- [c] register_hook raises ValueError for events that are not in the hooks dict. (gold: `src/requests/models.py:207-216`)
- [d] Session.send dispatches the 'response' hook after adapter.send; a pre-send dispatch would go before adapter.send. (gold: `src/requests/sessions.py:673-748`)
- [e] merge_hooks merges session and request hooks and special-cases empty 'response' lists. (gold: `src/requests/sessions.py:91-103`)

**Answer:**

> ## Current behavior
> 
> Hooks are keyed by event name; the only supported event today is `response`, and new hook dictionaries are initialized with an empty list for each supported event (`src/requests/hooks.py:7-16`). Hook registration rejects event names not already present in the request's hook map; callable hooks are appended, and iterables contribute their callable members (`src/requests/models.py:206-216`). Dispatch runs hooks in order, passes the current data plus keyword arguments, and replaces that data when a hook returns a non-`None` value (`src/requests/hooks.py:22-33`).
> 
> A request’s hooks are merged with session hooks during preparation (`src/requests/sessions.py:483-498`); the merge helper has special empty-list handling keyed specifically to `response`, then otherwise merges settings (`src/requests/sessions.py:91-103`). In `Session.send`, Requests fills defaults/resolves proxies, validates the input is a `PreparedRequest`, selects an adapter, sends through it, sets elapsed time, and only then dispatches `response` (`src/requests/sessions.py:678-710`). Thus the current response hook sees a `Response`, not a request about to be transmitted. Redirect handling follows response dispatch, and redirect resends go through the send path (`src/requests/sessions.py:709-724`; `src/requests/sessions.py:280-281`).
> 
> ## Relevant code
> 
> - Event inventory and defaults: `src/requests/hooks.py:7-16`.
> - Common dispatch behavior: `src/requests/hooks.py:22-33`.
> - Hook registration and unsupported-event rejection: `src/requests/models.py:206-216`.
> - Request/session hook merge: `src/requests/sessions.py:91-103`; session preparation supplies that merged result: `src/requests/sessions.py:483-498`.
> - Send lifecycle and response event point: `src/requests/sessions.py:673-710`.
> - Adapter transmission is invoked at `adapter.send(request, **kwargs)` (`src/requests/sessions.py:696-704`).
> 
> ## Suggested change locations
> 
> 1. Add `pre_send` to the supported event inventory in `src/requests/hooks.py:7-16`. That makes it available in default request/session hook maps and permits registration through the existing validation (`src/requests/models.py:206-216`).
> 2. In `Session.send`, dispatch `pre_send` after request preparation/settings resolution and adapter selection but immediately before `adapter.send` (`src/requests/sessions.py:691-704`). The callback should receive the `PreparedRequest`; if it may replace the request, retain the value returned by `dispatch_hook` before sending, consistent with dispatch’s replacement semantics (`src/requests/hooks.py:22-33`). Decide whether/how the `kwargs` supplied to the adapter should be passed to these hooks; response hooks currently receive them (`src/requests/sessions.py:709-710`).
> 3. Update `merge_hooks`’s special-case logic: it currently tests only whether the `response` value is an empty list (`src/requests/sessions.py:91-103`). With a second event, empty values for either event must not accidentally discard hooks on the other event; preserve the existing response behavior while defining the intended empty-list semantics for both.
> 4. Add or update hook documentation/tests for the new event, especially the callback’s data type, return/replacement behavior, and whether hooks run on each redirect transmission. The redirect flow invokes the send path again (`src/requests/sessions.py:280-281`).
> 
> For request signing, a `pre_send` callback must modify/sign the final `PreparedRequest` (headers/body/URL as appropriate) before it reaches the adapter. The snapshot shows Requests' dispatch mechanism and adapter boundary; any signature algorithm itself is application-specific and not present here.
> 
> ## Open questions and limits
> 
> The ticket does not specify whether `pre_send` callbacks may replace the `PreparedRequest`, what keyword arguments they should receive, or whether their empty-list behavior should exactly parallel `response`. Those are API decisions; the proposal above follows the existing dispatch convention, but should be made explicit and tested. The snapshot does not establish transport-library internals beyond the adapter call boundary.

---

## A12 (flask)

**Ticket:** New team member question: when a request hits a Flask app, how is the URL matched to a view function and how is that function called? Please point out which part is done by Werkzeug.

**Checklist:**

- [a] add_url_rule (used by @route) creates a Rule, adds it to url_map and stores the view in view_functions[endpoint]. (gold: `src/flask/sansio/app.py:604-661`)
- [b] RequestContext.match_request calls url_adapter.match(return_rule=True) and stores url_rule and view_args, or the routing_exception. (gold: `src/flask/ctx.py:357-365`)
- [c] Flask.dispatch_request raises a stored routing exception, answers automatic OPTIONS, and calls view_functions[rule.endpoint](**view_args). (gold: `src/flask/app.py:842-865`)
- [d] create_url_adapter binds url_map to the WSGI environ (a Werkzeug MapAdapter). (gold: `src/flask/app.py:401-439`)
- [e] The matching algorithm itself (Map/Rule/MapAdapter.match) lives in Werkzeug, which is not in the snapshot.

**Answer:**

> ## Current behavior
> 
> Flask prepares a URL adapter for a request by binding its URL map to the request environment; it also supplies server-name and subdomain settings. If there is no request, it can create an adapter from application configuration, or return `None` when no server name is configured. [Werkzeug](https://werkzeug.palletsprojects.com/) provides the `MapAdapter` and the matching operation: Flask calls `url_adapter.match(return_rule=True)` and stores the returned rule and captured URL arguments on the request. Matching happens when the request context is pushed, after the session is opened so custom converters can access it. (The adapter construction and bind call are shown at `src/flask/app.py:401-439`; the match call and result assignment at `src/flask/ctx.py:357-365`; timing at `src/flask/ctx.py:380-394`.)
> 
> A routing `HTTPException` raised during matching is saved as `request.routing_exception`; during dispatch Flask raises it rather than calling a view. For a successful match, Flask looks up the view function using the matched rule’s endpoint, passes the captured `view_args` as keyword arguments, and wraps the call in `ensure_sync`. Automatic `OPTIONS` is returned instead when the rule enables it and the request method is `OPTIONS`. (`src/flask/ctx.py:361-365`; `src/flask/app.py:842-865`.)
> 
> The call is part of Flask’s full dispatch flow: request-started signal and preprocessing run first; dispatch runs only if preprocessing returned `None`; exceptions are handled and the result is finalized into a response. (`src/flask/app.py:867-883`.) `ensure_sync` is the compatibility point for calling synchronous or asynchronous view functions. (`src/flask/app.py:863-865`.)
> 
> ## Relevant code
> 
> - Flask initializes its URL map as a `url_map_class` instance. (`src/flask/sansio/app.py:390-407`.)
> - `add_url_rule` creates a rule, chooses/defaults its endpoint and methods, adds the rule to the map, and associates the endpoint with the supplied view function. `GET` is the default method; automatic `OPTIONS` is enabled by default if `OPTIONS` was not explicitly among the methods. (`src/flask/sansio/app.py:605-661`.)
> - Flask binds the map to the request environment to get a Werkzeug `MapAdapter`, then calls the adapter’s `match` method. (`src/flask/app.py:401-439`; `src/flask/ctx.py:357-365`.) Werkzeug therefore does the URL-rule matching and returns the matched rule plus converted path arguments; Flask uses the endpoint and arguments to select and call its registered function. The precise internals of Werkzeug’s matcher are outside this repository snapshot.
> 
> ## Suggested change locations
> 
> - For matching policy, URL converters, or URL-map configuration, investigate Flask’s URL-map setup and adapter creation (`src/flask/sansio/app.py:390-407`; `src/flask/app.py:401-439`), and the Werkzeug routing API it delegates to.
> - For how a successful match is dispatched to a callable, change or investigate `Flask.dispatch_request` (`src/flask/app.py:842-865`). For mapping rules/endpoints to functions, use `add_url_rule` (`src/flask/sansio/app.py:605-661`).
> - For match timing or interception of match results/errors, look at `RequestContext.match_request` and its invocation during `push` (`src/flask/ctx.py:357-365`, `src/flask/ctx.py:391-394`).
> 
> ## Open questions and limits
> 
> No behavior change is specified, so these are likely investigation points rather than a concrete patch recommendation. This snapshot shows Flask’s delegation to Werkzeug but not Werkzeug’s implementation of route matching; details beyond the adapter API should be verified in the relevant Werkzeug version. The request-context code also permits `url_adapter` to be `None`, in which case this context does not call `match_request` (`src/flask/ctx.py:391-394`).
