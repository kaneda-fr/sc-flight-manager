# Price reader

Reads the commodity terminal from the pictures the player takes in the game (Print Screen) and uses those prices in the
trade advice instead of the older ones from UEX. Agreed with the pilot 2026-12-30. Background, engine trials and prior
art: [commodity trading plan](2026-12-23-commodity-trading-plan.md), "Sending prices to UEX".

Nothing is sent anywhere: sending to UEX is a later step. SCFM takes no picture itself and sends the game no key.

## Models: downloaded once

- Two files (PP-OCRv6 small, Apache-2.0, by PaddlePaddle, ONNX conversion by RapidAI), 31 MB together. They are not in the
  installer nor in the repository.
- They live in `<cache>/ocr/` (`%LOCALAPPDATA%\scfm\ocr` on Windows), which updates never touch. **One copy, one
  download:** the app and the installer look there first; a file with the right size and SHA-256 is never fetched again.
- Source: this project's own GitHub release `ocr-models-1` (a pre-release, so that "latest" stays the app). The tag is not a
  version: `update_check` ignores it. Other models would get another tag and other names.
- A download goes to `*.part`, is checked (size, SHA-256), then renamed. Anything else is refused and deleted.
- **In the app:** the "Price reader" section of the SCFM window: `Download and activate (31 MB)`, progress; then active by itself, with a `Deactivate` button
  and `Remove`.
- **In the installer:** an unticked task "Price reader: download its files (31 MB)". Not shown when both files are
  there with the right size. A failed download never fails the installation: the app's button is still there.
- Installed and never switched off means on.

| File | Bytes | SHA-256 |
|---|---|---|
| `PP-OCRv6_det_small.onnx` | 9929594 | `090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f` |
| `PP-OCRv6_rec_small.onnx` | 21234383 | `6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884` |

## Engine

`onnxruntime` ships in the installer (program code is not downloaded later). No OpenCV, shapely, pyclipper or RapidOCR:
the picture steps are ours, with numpy and Pillow. Two threads at most. The engine takes about 580 MB and does not give
it back when deleted, so it runs in a child process (this program with `--read-pictures`, below normal priority), started
for the first picture and ended after two quiet minutes; SCFM itself never imports numpy or onnxruntime.

## Reading a picture

1. Right half of the picture, 1500 px high at most. Find the text, straighten each piece, read it. No angle classifier.
2. A row is an amount ("12,000 SCU") with a price under it ("¤ 7,126/SCU") and a name on its left, on one to three lines.
3. The price is read twice (whole picture, then its line alone, enlarged, without the currency symbol). Equal: sure.
4. The page: "SHOP QUANTITY" beside the rows is the BUY page (the player pays this; the amount is the stock). "AVAILABLE CARGO
   SIZE" is LOCAL MARKET VALUE (the shop pays this; the amount is what the shop holds, not what it still takes).
   Checked 2026-12-30 on the pilot's 26 Levski pictures: UEX's buy prices match the first page and its sell prices the second,
   but for one that UEX had not updated.
5. The name is matched with the list of commodities UEX gives. No single close match: the row is not used.
   "SIZE 4" must match exactly: numbers in names are never approximated.
6. A row without a full price or name is counted as not read, never guessed.

## Using the prices

- Only pictures taken after SCFM started, one at a time, while the reader is on. The game's own ScreenShots folder.
- The terminal is the commodity terminal of the place the player is at (telemetry). Place unknown: rows are shown, not used.
- Sure rows replace UEX's price and stock for that terminal at once, dated with the picture's time. UEX wins again when its
  own row is newer. The room left for a sale is never taken from the picture.
- UEX dates a row once for both its sides, and a picture shows one side. The row is split: the side read is dated with
  the picture, the other side keeps UEX's price and UEX's date.
- A terminal UEX lists no such commodity for gets a new row. Places with several commodity terminals: none is used.
- Read prices are used only while the reader is installed and on.
- A row is **to check** when the two readings differ, or when the price is more than twice or less than half UEX's.
  Unused until the player presses `Right` or types the price.
- Prices read are kept in `<cache>/prices_read.json` for 7 days, as old as the advice accepts.
- A picture whose every row was read for sure, used and saved goes to the Recycle Bin (user, 2026-12-30: "it only removes
  the ones correctly OCR as commodity"). Any other picture stays. None is copied or changed; nothing of them is logged.
- **New pictures** (`PictureWatch`, `scfm/gamedata/shell_folder.py`): Windows watches the folder and SCFM reads its flag every
  2 s, without touching the disk. The folder is listed only on a change, and once a minute in case one was missed.
- **Top display of the cockpit:** `DATA ACQUISITION` with `READING`, then for 12 s the prices of this terminal so far, those to
  check and those not read. Nothing for a picture that is no terminal.

## Checks

Fake engine for the row logic; made-up pictures (drawn in the tests) for the finder; a local server for the download.
The pilot's 26 Levski pictures are checked on the Mac by hand and never enter the repository. Load on the gaming PC and
other terminals' styles: measured there.
