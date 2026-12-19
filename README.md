# Battle Zone: Telegram Mini App

Papka tarkibi:

- `public/index.html` o'yin (shashka va shaxmat), avvalgi faylingiz, Telegram uchun moslangan
- `public/tg.js` o'yinning onlayn qismini o'zimizning serverga ulaydigan ko'prik
- `engine.py` shashka va shaxmat qoidalari (serverda har bir yurishni tekshiradi)
- `server.py` veb-server + ma'lumotlar bazasi (SQLite) + Telegram bot. Qo'shimcha kutubxona kerak emas, faqat Python 3.9+

## 1. Botni yaratish
1. Telegramda @BotFather ga `/newbot` yozing, nom va username bering, **token** oling.
2. Serverni HTTPS bilan internetga chiqaring (pastga qarang). Telegram Mini App uchun https majburiy.

## 2. Sozlash va ishga tushirish
```
cp .env.example .env     # ichidagi 4 qiymatni to'ldiring
python3 server.py
```
Bot `/start` ga "O'ynash" tugmasi bilan javob beradi. Chap pastdagi menyu tugmasi ham o'yinni ochadi.

## 3. Serverni qayerga qo'yish
- **VPS** (Hetzner, DigitalOcean va h.k.): `python3 server.py` ni systemd yoki `screen` bilan ishlating, oldiga Caddy yoki nginx qo'yib HTTPS oling (Caddy: `domen.uz { reverse_proxy localhost:8080 }`).
- **Render / Railway / Fly.io**: "Web Service", start buyrug'i `python3 server.py`, `.env` dagi qiymatlarni Environment bo'limiga kiriting. Bazani saqlash uchun doimiy disk (volume) ulang va `DB_PATH=/data/battlezone.sqlite` qo'ying. Aks holda har qayta ishga tushganda reyting o'chadi.
- Sinash uchun: kompyuteringizda `cloudflared tunnel --url http://localhost:8080` https manzil beradi.

## 4. Do'st taklifi havolasi
Oddiy holatda havola `t.me/BOT?start=j-...` ko'rinishida bo'ladi: do'st botni ochadi va "Taklifga qo'shilish" tugmasini bosadi.
Bir bosishda ochilishi uchun BotFather da `/newapp` orqali Mini App yarating (URL = PUBLIC_URL), berilgan qisqa nomni `APP_SHORT_NAME` ga yozing.

## Lokal sinov (Telegramsiz)
```
DEV=1 python3 server.py
```
Brauzerda `http://localhost:8080/?dev=ali` va ikkinchi oynada `?dev=vali` oching. Ikki "o'yinchi" onlayn o'ynay oladi. `DEV=1` ni serverda hech qachon yoqmang.

## O'yin qoidalari va soat
- Onlayn o'yinda **har bir yurish uchun 1 daqiqa**. Vaqt tugasa, yurish navbatidagi o'yinchi yutqazadi. Vaqtni `.env` dagi `MOVE_SECONDS` o'zgartiradi (standart 60).
- Soat **serverda** yuradi: ilova yopilsa ham, raqib ketsa ham o'yin vaqt tugagach o'zi tugaydi. Soatni telefonda o'zgartirib aldab bo'lmaydi.
- Server har bir yurishni **o'zi tekshiradi** (`engine.py`). Noqonuniy yurish, navbatsiz yurish va soxta "g'alaba" rad etiladi.
- Ilovani yopib qayta ochsangiz, **tugamagan o'yinga avtomatik qaytasiz**. Bosh sahifada ham "Tugamagan o'yiningiz bor" tugmasi chiqadi.
- 20 soniyada raqib topilmasa, "kompyuter bilan o'ynash" taklif qilinadi.
- Juftlashishda reytingi yaqin raqib tanlanadi.
- Durang taklifi, revanj (ranglar almashadi), taslim bo'lish, yurishlar ro'yxati.
- Shaxmat: piyoda tanlovi (vazir, rux, fil, ot), uch marta takrorlanish va material yetishmasligi bo'yicha durang.
- Kompyuterga qarshi: yurishni qaytarish.
- Telegram: til avtomatik aniqlanadi, yurishda tebranish va ovoz (🔊 tugmasi bilan o'chiriladi), o'yin paytida ilovani tasodifan yopishdan ogohlantirish.
- Himoya: har bir foydalanuvchiga sekundiga ~12 so'rov, chatda 0,7 soniyada 1 xabar.

## Hozirgi cheklovlar
- Yurishlar va soat serverda tekshiriladi, lekin **reyting hali brauzerda hisoblanadi**. Texnik foydalanuvchi o'z reyting yozuvini soxtalashtira olishi mumkin. Keyingi qadam: reytingni ham serverda hisoblash.
- Chatda so'kinishni filtrlash va shikoyat/bloklash tugmalari yo'q.
- Yangilanishlar har 1-2 soniyada so'rov (polling) bilan keladi. Bir necha yuz bir vaqtdagi o'yinchigacha yetadi. Undan ko'pi uchun WebSocket va Postgres kerak.

## Til tanlash (yangi)
- Botga birinchi `/start` bosilganda til tanlanadi (O'zbekcha / Русский / English). Tanlov bazada saqlanadi va o'yin shu tilda ochiladi.
- Tilni keyin `/lang` buyrug'i yoki xabar ostidagi "🌐 Til" tugmasi bilan o'zgartirish mumkin. O'yin ichidagi UZ/RU/EN tugmasi ham serverga yoziladi.
- `PUBLIC_URL` da `https://` unutilsa, server o'zi qo'shadi. `DB_PATH` papkasi bo'lmasa, server yiqilmay, vaqtinchalik bazaga o'tadi.

## Profil: ism va rasm (yangi)
- Profil sahifasida "✏️ Profilni tahrirlash": ism (1–20 belgi) va galereyadan rasm. Rasm telefonda 160x160 JPEG ga kichraytirilib serverga yuboriladi (SQLite ichida saqlanadi).
- Tanlangan ism Telegram ismidan ustun turadi va reyting jadvalida, raqibga ham shu ko'rinadi. Rasm bosh sahifada, profilda va reytingda chiqadi.
- Rasm va ism ham `DB_PATH` dagi bazada turadi: volume ulanmasa, har deployda o'chadi.

## Bot xabarnomalari va buyruqlar (yangi)
- Ilovani yopib ketgan o'yinchiga bot yozadi: raqib yurish qildi, do'st taklifni qabul qildi, vaqt tugadi (bir o'yin uchun 45 soniyada bittadan ko'p emas).
- `/top` reyting jadvali (TOP-10, shashka va shaxmat), `/me` mening natijalarim va o'rnim.
- O'yin tugagach "📤 Natijani ulashish" tugmasi.
- Egasi uchun: botga `/id` yozing, chiqqan raqamni Railway'da `ADMIN_ID` ga qo'ying. Keyin `/stats` (foydalanuvchilar statistikasi) va `/broadcast matn` (hammaga xabar, avval tasdiqlanadi) ishlaydi.
