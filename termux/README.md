# ফোনে (Termux) চালানোর নিয়ম

PC, Docker বা root কিছুই লাগে না। App আপনার ফোনেই চলে এবং Chrome-এ খোলে।

**লাগবে:** Android 7 বা তার পরের version, প্রায় 1 GB খালি জায়গা, প্রথমবার internet।
Termux অবশ্যই [F-Droid](https://f-droid.org/packages/com.termux/) বা [GitHub](https://github.com/termux/termux-app/releases) থেকে নেওয়া version হতে হবে।

## প্রথমবার install

Termux খুলে এই লাইনটি copy-paste করে Enter চাপুন। কাজ শেষ হওয়া পর্যন্ত Termux খোলা রাখুন।

```
curl -fsSL https://raw.githubusercontent.com/spasxz/bulk-image-downloader/main/get.sh | bash
```

শেষে "Install শেষ!" লেখা দেখাবে।

## প্রতিবার চালানো

Termux-এ লিখুন:

```
imgdl
```

Browser নিজে খুলে যাবে। না খুললে Chrome-এ লিখুন: `http://localhost:8080`

1. Website URL দিয়ে **Scan website** চাপুন।
2. Image এলে **Select all** অথবা পছন্দের image বাছুন।
3. **Download selected** বা **Download all**, তারপর **Create ZIP** চাপুন।
4. ZIP ফোনের Download folder-এ চলে যাবে।

বন্ধ করতে Termux-এ ফিরে `CTRL` চেপে `C` চাপুন।

## JavaScript website (ঐচ্ছিক)

বেশির ভাগ website এমনিতেই কাজ করে। কোনো site-এ image না এলে Chromium যোগ করুন। Download প্রায় 350 MB, জায়গা নেয় প্রায় 1.5 GB, তাই Wi-Fi ব্যবহার করুন। কমপক্ষে 4 GB RAM থাকলে ভালো।

```
imgdl js
```

তারপর আবার `imgdl` চালান।

## সমস্যা হলে

| সমস্যা | সমাধান |
|---|---|
| `imgdl: command not found` | Install-এর লাইনটি আবার চালান |
| Package download হচ্ছে না | `termux-change-repo` চালিয়ে অন্য mirror বাছুন, তারপর আবার install |
| Scan মাঝপথে বন্ধ হয়ে যায় | ফোনের Settings → Apps → Termux → Battery → **Unrestricted** দিন |
| `[Process completed (signal 9)]` | Android memory বাঁচাতে বন্ধ করেছে। অন্য app বন্ধ করে আবার `imgdl` চালান; Scan options-এ Concurrent requests কমিয়ে 3 দিন |
| Image কম আসে | `imgdl js` দিন, এবং Scan options-এ Maximum pages বাড়ান |
| ফোনের জায়গা ভরে যাচ্ছে | App-এ Settings → **Clean up now** |

## নতুন version ও মুছে ফেলা

```
imgdl update
```

আগের scan ও ZIP থেকে যায়।

সব মুছতে (আগের scan ও ZIP-সহ):

```
rm -rf ~/image-downloader ~/image-downloader-data $PREFIX/bin/imgdl
```

> শুধু নিজের website বা যেটি ব্যবহারের অনুমতি আছে সেটিই scan করুন।
