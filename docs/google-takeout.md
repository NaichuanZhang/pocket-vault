# Google Photos → phone

## Why Takeout and not the API

Since **March 31, 2025** the Google Photos Library API only returns media that the calling app uploaded itself.
A third-party tool can't list or download your existing library any more, and rclone's `googlephotos` backend
hits the same limit. **Google Takeout** is the only supported way to get the whole library out with its
metadata.

## Steps

1. On the phone, open [takeout.google.com](https://takeout.google.com) and tick **only Google Photos**.
2. Choose **.zip**, a 50 GB part size (fewer parts), and *Send download link via email*, exported once.
3. Wait for the email. It can take hours to days. The links expire after **7 days**.
4. Open the email **on the phone** and tap each part's link in **Firefox**. It may ask you to sign in again.
   Files land in `Download/` as `takeout-<date>-001.zip`, `-002.zip` and so on.
5. Do nothing else. Two minutes after a part finishes downloading (no `.part` file, size unchanged),
   `backup-dash` starts `gphotos-import run`. Watch the **Google Photos (one-time move)** card.

You can also run it by hand: `gphotos-import scan`, `gphotos-import run [zip…]`, `gphotos-import status`.

## What the importer does

- Checks every zip with `testzip()` first. A corrupt part is marked failed and isn't retried automatically;
  download that part again.
- Matches each photo to its JSON sidecar. Google truncates the names (`IMG_1.jpg.supplemental-metad.json`),
  writes `(1)` duplicates as `IMG(1).jpg` → `IMG.jpg(1).json`, and gives `-edited` copies the original's
  sidecar. All of these are handled.
- Looks the sidecar up in **every** part of the export. Google often puts a photo in one zip and its `.json` in
  another (in a real 2-part, 15 GB export that was 3,303 of 7,831 items). Live Photo videos (`IMG_1234.MOV`) have no
  `.json` of their own and take their photo's. After each run, `gphotos-import fixdates` re-checks every item
  imported without metadata, using all the zips now present, and moves it into its real `YYYY/MM`. You can also
  run it by hand.
- Sets the **taken time** from `photoTakenTime`, then `creationTime`, then a date in the filename
  (`IMG_20190704_…`, `PXL_…`, `Screenshot_…`), then the zip entry date. The file is saved to
  `Google-Photos/YYYY/MM/` with that time as its mtime, so galleries sort it correctly.
- **Dedupes by SHA-256** against everything already in `iCloud-Photos/` and in earlier zips. A duplicate is
  only recorded, never copied. Photos synced to both services are kept once.
- Writes one JSON line per item to `Google-Photos/_takeout/<zip>.jsonl`: path, taken time, GPS, album,
  people, description, SHA-256 and `duplicate_of`. This becomes part of the tier-2 index.

## Verify, then free up Google storage

1. Compare **imported + duplicate** counts against the item count Google shows, and spot-check a few albums.
2. Keep the zips until tier 2 holds the files. They're your proof of a complete export.
3. Only then delete from Google Photos, or stop uploading to it. If Photos was what pushed the account past
   15 GB, Gmail + Drive may now fit the free tier and Google One can be cancelled. If you subscribed through
   the iOS app, cancel in iPhone *Settings → Apple ID → Subscriptions*.

pocket-vault never deletes anything from Google. Those last steps are yours.
