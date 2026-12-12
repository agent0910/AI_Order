# WhatsApp Order Cleaner — Turn Daily Shop Messages into a Clean Excel Sheet

Built for a small FMCG distributor handling ~200 messy WhatsApp orders a day from ~80 retail shops. Instead of two staff members spending 3 hours every morning reading Hinglish texts, counting cartons/dozens, and typing orders into Excel by hand, this web tool turns a batch of raw WhatsApp messages into a clean, ready-to-download CSV order sheet—while safely holding back anything unclear for a quick human check.

---

## What This Tool Does

1. **Reads messy real-world WhatsApp messages**: Understands English, Hinglish (`"2 peti parle g"`, `"5kg chini"`, `"1 ctn good day"`), shorthand (`"coke"` for Coca-Cola 750ml), and voice-note text transcripts (`"haan bhaiya wo... teen... aashirvaad atta paanch kilo wala"`).
2. **Converts packs into exact base units automatically**: Multiplies `peti`, `carton`/`ctn`, `case`, and `dozen` accurately using your 11-item product catalog (`P01`–`P11`).
3. **Never guesses when something is unclear**: Any ambiguous item (like `"2 surf excel"` when you stock both `500g` and `1kg`), unknown phone number without a shop name, repeat-order request (`"same as last week"`), cancellation (`"cancel the sugar from my previous order"`), or casual greeting (`"Good morning sir"`) is kept **out** of the CSV and placed in a separate **Needs Human Review** section with a plain-English reason why.
4. **Exports an Excel-ready 4-column CSV**: Every verified row has exactly **Shop Name**, **Product (P01–P11)**, **Quantity (Base Units)**, and **Notes** (like `"urgent"` or `"deliver before Saturday"`).

---

## How Your Staff Should Use It Each Morning

1. **Open the web app** (no login or password needed).
2. **Paste today's WhatsApp messages** into the text box—or click **Upload `.txt`** if you exported the chat from WhatsApp.
   - *Want a quick test first?* Click **Load 9 Sample Messages** (or **Preview Sample Output (No Key)** to inspect a sample result immediately).
3. **Click "Process Orders with AI"**.
   - Even if you paste 200 messages at once, the app processes them in smooth batches with a live progress bar.
4. **Check the "Needs Human Review" section first**:
   - **Ambiguous products** (like `"2 surf excel"`): Click **Assign P07: Surf Excel 500g** or **Assign P08: Surf Excel 1kg** right on the card to move it straight into your clean order table.
   - **Missing shop name** (like an order from `+91-98XXXXXX21`): Check your phone contacts, type the shop's name in the box on the card, and click **Approve to Clean Orders**.
   - **Cancellations & "same as last week"**: Handle those manually against your billing/order book, then click **Dismiss**.
   - **Greetings / casual chat** (`"Good morning sir"`): Click **Dismiss Casual Chat** to clear them out of view.
5. **Click "Download Clean CSV"** and open the downloaded file directly in Microsoft Excel (UTF-8 formatted so text opens cleanly on Windows).

---

## What It Cannot Do Yet

To keep your order sheet trustworthy, here is what this version intentionally **does not** do:

- **No direct WhatsApp connection**: Staff copy-paste messages or upload a `.txt` chat export; the app does not read your WhatsApp inbox automatically.
- **No voice-audio playback or speech-to-text**: Voice notes must already be transcribed to text (like WhatsApp's built-in voice transcript).
- **No past order memory or customer phonebook**: Because there is no order database yet, it cannot look up `"same as last week"`, cannot automatically edit yesterday's order when a shop says `"cancel the sugar"`, and cannot recognize a shop purely from its phone number.
- **Fixed 11-item catalog (`P01`–`P11`)**: Products outside these 11 SKUs (or different pack sizes like `Coke 2L` or `Atta 10kg`) are flagged for human review rather than forced into the wrong SKU. Adding more products requires updating the catalog list.
- **No billing, pricing, or GST calculation**: It outputs quantities and delivery notes for dispatch/order entry only.

---

## Assumptions Made Where Details Were Missing

1. **Pure numbers in the CSV Quantity column**: By default, **Quantity (Base Units)** exports as a plain number (e.g., `96` instead of `96 packets`) so Excel formulas like `=SUM()` and pivot tables work out of the box. A checkbox next to the download button lets staff include the unit word (`96 packets`) if they prefer.
2. **Product column includes SKU + Name**: Each clean row writes e.g. `P01 - Parle-G 80g` in the **Product** column so both the catalog SKU (`P01`–`P11`) and the item name are visible in the 4-column CSV.
3. **Wholesale box word variations**: In Hinglish, shopkeepers often mix `peti`, `ctn`, `carton`, and `case`. When a product has only one bulk box conversion in the catalog (e.g., `48` for Parle-G and Good Day, `96` for Maggi, `24` for Coca-Cola 750ml, `9` for Thums Up 2L), any of those bulk box terms maps to that catalog size. `dozen` / `darjan` always equals `12` for countable items. For any item marked `Pack conversions: n/a` (such as Tata Salt, Amul Butter, Surf Excel, Atta, or loose Sugar in a `bori`), bulk box orders are **flagged for review** instead of guessed.
4. **Partial orders in one message**: If one message contains a clear item and an unclear item (for example, `"5kg chini and 2 surf excel - Lakshmi Stores"`), the clear item goes into the clean CSV while only the unclear item goes to **Needs Human Review**.
5. **Non-orders remain visible in Review (not in CSV)**: Casual greetings (`"Good morning sir"`) are listed under **Needs Human Review → Casual Chat** (and excluded from the CSV) so staff can verify nothing real was accidentally ignored.

---

## Free Setup & Hosting (100% Free Stack, Zero Committed Keys)

This app uses only **free-tier** tools and hosting:
- **Backend & Web UI**: Python (`Flask`) + vanilla HTML/CSS/JS (no paid services, no login wall).
- **AI Engine (choose any free tier)**:
  - **Google AI Studio (Gemini)** — `GEMINI_API_KEY` (default: `gemini-3.5-flash-lite`)
  - **Groq** — `GROQ_API_KEY` (default: `llama-3.3-70b-versatile`)
  - **OpenRouter** — `OPENROUTER_API_KEY` (default: `openrouter/free`)

### Run Locally
```bash
pip install -r requirements.txt
cp .env.example .env
# Add your free GEMINI_API_KEY (or GROQ_API_KEY / OPENROUTER_API_KEY) inside .env
python app.py
```
Then open `http://localhost:5000` in your browser. (You can also paste a free API key directly into the browser's **Setup Free AI Key** bar for your current session without creating a `.env` file.)

### Deploy Publicly for Free (No Login Required)
- **Vercel** (included `vercel.json` + `api/index.py`): Import this GitHub repo in Vercel, add `GEMINI_API_KEY` (or `GROQ_API_KEY` / `OPENROUTER_API_KEY`) under **Project Settings → Environment Variables**, and deploy. Visitors open the URL with zero login wall.
- **Render** (included `Procfile`): Create a free Web Service pointing to this repo (`gunicorn app:app --bind 0.0.0.0:$PORT --timeout 120`) and add your free API key in **Environment**.
- **Hugging Face Spaces** (included `Dockerfile`): Create a Docker Space, add your free API key in **Settings → Variables and secrets**, and push the repo.

### Run Automated Tests
```bash
python -m unittest discover -s tests -v
```

---

## AI Tools Used (Transparency)

- **Development Assistant**: **Google Antigravity (Gemini)** was used to design, write, test, and verify the application code, validation guardrails, and documentation.
- **Runtime AI Order Parsing**: Uses free-tier LLM APIs (**Google Gemini via Google AI Studio**, **Groq**, or **OpenRouter**) solely for understanding messy Hinglish/English WhatsApp text, paired with deterministic Python code for strict catalog checks and pack-to-base-unit arithmetic.
