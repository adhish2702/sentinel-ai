# Sentinel AI on a phone

The phone shows what the computer works out. Database, models and video analysis stay on the computer, so it has to be on, Sentinel AI
has to run, and both have to be in the same Wi-Fi.

| Phone | How | Limits |
| --- | --- | --- |
| Android 8 or newer | An app file (APK), built on your computer | Not in the Play Store, so Android asks once whether the browser may install it |
| iPhone, iPad | The web app on the home screen | A file for iOS needs a Mac and an Apple developer account |

## Use it

```bash
python scripts/build_app.py          # Android only: once, and again after a change
python scripts/dev.py up --lan       # instead of "up"
```

Open <http://localhost:5173/phone> on the computer. It shows a QR code and the address. The same page then gives each phone its own steps.

`--lan` finds the address by itself. With several networks, name the right one: `up --lan 192.168.1.20`. Without
a name it follows the computer into another Wi-Fi: the page on the computer shows the new QR code within seconds. A phone keeps the old
address, so scan the code again. In the Android app, "Change address" does the same; on the iPhone, add the new page to the home screen.

If a phone gets no answer, the Windows firewall is the usual reason. Allow Node.js for private networks when Windows asks.

## Build the Android app

The build needs JDK 21 and the Android SDK with `platforms;android-36` and `build-tools;36.0.0`. It looks in `JAVA_HOME` and `ANDROID_HOME`,
then in `android/jdk` and `android/sdk` below `SENTINEL_RUNTIME_DIR`. Gradle fetches the rest. Together this takes about 2 GB.

- [JDK 21 from Adoptium](https://adoptium.net/temurin/releases/?version=21)
- [Android command-line tools](https://developer.android.com/studio#command-line-tools-only), then `sdkmanager "platforms;android-36" "build-tools;36.0.0"`

The result is `app/sentinel-ai.apk` in the runtime directory, and the server offers it at once. The first build creates a signing key in
`android/signing`. Keep that folder private and keep a copy: without it, a new version cannot replace the installed one.

## How it works

- One frontend for everything. The APK carries the built pages ([Capacitor](https://capacitorjs.com)) and asks for the address of the computer
  on the first start. The iPhone loads the same pages from the computer.
- With `--lan` only the web server listens on the network. It passes `/api` on; the API and the database stay on `localhost`.
- The app may only talk to addresses inside a home network over `http`. Any other address needs `https`.
- The app sends its session only to the computer that issued it: another address starts signed out. A link can fill in an address, but
  only the person can connect to it.
- An installed app keeps the session when it is closed, for as long as the server allows. A browser tab forgets it.

## Security

Inside the home network the connection is `http`, so passwords and data travel unencrypted. Anyone in the same Wi-Fi can open the sign-in page
and create an account. Use `--lan` at home, not in a café or an office. For use from outside, put the web server behind `https`
([DEPLOYMENT.md](DEPLOYMENT.md)); the app accepts such an address as it is.
