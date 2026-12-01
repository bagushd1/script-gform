# War GForm Timer

A lightweight, 100% client-side tool designed to automatically submit Google Forms at an exact scheduled time with millisecond precision. Zero backend, no Node.js runtime required, and zero dependencies.

---

## Features

- **100% Client-Side (Serverless)**: Self-contained in a single `index.html` file. Can be run locally by opening the file or hosted on GitHub Pages.
- **Direct Link Extraction**: Simply paste a Google Form link (`docs.google.com/forms/...` or `forms.gle/...`) and the tool automatically fetches and extracts all questions, options, and hidden tokens — with a manual HTML paste fallback.
- **High-Precision Scheduler**: Polls local system time every 50 milliseconds to trigger the submission at the exact target second.
- **Screen Wake Lock API**: Automatically prevents your device screen from sleeping or auto-locking while the timer is running (supported on modern browsers).
- **Interactive Visual Status**: Animated pulsing orange indicator when standing by, turning green instantly upon successful form submission.
- **CORS Bypass**: Posts form responses via a hidden iframe directly to the Google Form `/formResponse` endpoint.

---

## Usage

### 1. On Desktop / Laptop (Recommended)

1. Run the zero-dependency local Python server:
   ```bash
   python3 server.py
   ```
   *(Default port `5500`; pass a custom port if needed: `python3 server.py 5501`)*
2. Open `http://127.0.0.1:5500` in your web browser.
3. Paste the Google Form link (`docs.google.com/forms/...` or `forms.gle/...`) and click **Ekstrak dari Link**.
4. The form questions will appear automatically. Fill in your desired answers.
5. Set your target time (Hour : Minute : Second).
6. Click **Pasang Timer** and keep the tab active.

*(You can also open `index.html` directly or host it on GitHub Pages — it will automatically fall back to public CORS proxies or the collapsible Manual Source HTML mode.)*

### 2. On Mobile (Android / iOS)

1. Open the page in your mobile browser (via your hosted link or local network).
2. Paste the Google Form link and tap **Ekstrak dari Link** (or expand **Mode Manual** to paste `view-source:` HTML if the form requires login).
3. Fill in your answers, set the scheduled time, and tap **Pasang Timer**.
4. **Note:** Keep the browser tab open and active on screen until the target time arrives.

---

## Limitations

- **Active Tab Required**: Because mobile operating systems (iOS/Android) freeze background JavaScript to conserve battery, the browser tab must remain open and visible on screen.
- **Authentication & CAPTCHA**: This tool works with public Google Forms. Forms that require Google Account sign-in or use reCAPTCHA challenges cannot be automated via background HTTP POST.
- **Clock Accuracy**: The submission triggers based on your device's local system clock. Ensure your device clock is synchronized with internet time (NTP).
