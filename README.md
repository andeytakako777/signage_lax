# LAX TEKNOLOGI INDONESIA DIGITAL SIGNAGE 1.2

**PT. Lax Teknologi Indonesia** | lax.co.id | Service Excellence

---

## 📌 Deskripsi

Aplikasi **Digital Signage berbasis web** untuk menampilkan konten multimedia seperti:

* Gambar
* Video
* YouTube
* RSS News
* Web URL
* Running Text

Cocok untuk:

* Rumah sakit
* Perusahaan
* Informasi publik

---

## ⚙️ Persyaratan Sistem

* **Python**: 3.12.9+
* **OS**: Windows 10 / 11 (Server)
* **Browser Client**: Chrome / Firefox (disarankan)

---

## 📦 Library / Dependencies

Pastikan file `requirements.txt` tersedia.

Install semua library:

```bash
pip install -r requirements.txt
```

Contoh library yang digunakan:

* Flask
* Flask-SocketIO
* requests
* qrcode
* dll

---

## 🚀 Instalasi & Menjalankan

```bash
# 1. Clone repository
git clone https://github.com/username/project-saya.git

# 2. Masuk folder project
cd project-saya

# 3. Install dependencies
pip install -r requirements.txt

# 4. Jalankan server
python app.py
```

Server akan berjalan di:

```
http://0.0.0.0:5000
```

---

## 🌐 Akses Aplikasi

| URL                    | Keterangan      |
| ---------------------- | --------------- |
| http://[IP]:5000/      | Tampilan Client |
| http://[IP]:5000/admin | Admin Panel     |

**Login Admin Default:**

* Username: admin
* Password: admin123

---

## 🖼️ Upload Gambar & Media

### 📁 Cara Upload via Web

1. Masuk ke **Admin Panel**
2. Pilih menu **Content**
3. Klik **Tambah Konten**
4. Upload file gambar / video
5. Simpan

---

### 📂 Cara Upload Manual ke Server

1. Masukkan file ke folder:

```
/static/uploads/
```

2. Gunakan format:

* Gambar: `.jpg`, `.png`
* Video: `.mp4`, `.webm`, dll

---

### 🧪 API Upload

Endpoint:

```
POST /upload
```

Contoh menggunakan Python:

```python
import requests

url = "http://localhost:5000/upload"
files = {'file': open('gambar.jpg', 'rb')}

response = requests.post(url, files=files)
print(response.json())
```

---

## 🧩 Fitur Utama

### 📺 Konten

* Multiple Text & Image (playlist)
* Video lokal & streaming
* YouTube auto-detect durasi
* RSS News
* QR Code Generator
* Running Text

### ⚙️ Sistem

* Multi Client Monitoring (WebSocket)
* Schedule konten
* Volume control
* Lisensi berbasis Machine ID

### 🎨 Tampilan

* Layout: Fullscreen / Split / Quad
* Custom background
* Progress bar
* Jam, tanggal, cuaca, saham

---

## 🚨 Emergency API

```
POST /api/emergency/trigger
```

Body:

```json
{
  "signal": 1
}
```

Keterangan:

* 1 = Kebakaran
* 2 = Gempa
* 3 = Banjir
* 4 = Siaga
* 5 = Normal

---

## 🔗 API Endpoint

| Method | Endpoint          | Fungsi         |
| ------ | ----------------- | -------------- |
| GET    | /api/content      | Ambil konten   |
| POST   | /api/content      | Tambah konten  |
| PUT    | /api/content/<id> | Update         |
| DELETE | /api/content/<id> | Hapus          |
| GET    | /api/clients      | List client    |
| POST   | /api/reload       | Reload         |
| POST   | /api/register     | Aktivasi       |
| POST   | /api/settings     | Simpan setting |
| POST   | /upload           | Upload file    |

---

## 📁 Struktur Project (Contoh)

```
project-saya/
│── app.py
│── requirements.txt
│── static/
│   └── uploads/
│── templates/
│── README.md
```

---

## 📝 Catatan

* Pastikan port 5000 tidak digunakan
* Gunakan Python sesuai versi (3.12+)
* Untuk production gunakan **Gunicorn / Nginx**

---

© 2024 PT. Lax Teknologi Indonesia
