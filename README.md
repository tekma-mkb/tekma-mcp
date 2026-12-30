# Tekma MCP · version-15

Konektor Model Context Protocol (MCP) untuk analisis laporan dan dokumen **Frappe / ERPNext v15**. Gunakan branch `version-15` untuk instalasi dan pembaruan.

Sembilan tool tersedia untuk membaca data sesuai izin akun OAuth. Konektor tidak menyediakan tool untuk membuat, mengubah, menghapus, atau menyetujui transaksi.

## Instalasi

Siapkan Frappe Bench v15, Python 3.10 atau lebih baru, Redis, MariaDB yang mendukung transaksi `READ ONLY` dan `max_statement_time`, serta domain HTTPS. Uji dahulu di staging.

Nama repositori GitHub adalah `tekma-mcp`. Nama aplikasi di Bench adalah `tekma_mcp`. Jalankan dari direktori bench. Ganti `erp.example.com` dengan nama site Anda.

```bash
SITE=erp.example.com
bench get-app --branch version-15 https://github.com/tekma-mkb/tekma-mcp.git
bench --site "$SITE" install-app tekma_mcp
bench --site "$SITE" migrate
bench build --app tekma_mcp
bench restart
```

Pastikan reverse proxy meneruskan header `Authorization` dan kedua URL `/.well-known/` pada tabel endpoint ke Frappe.

## Konfigurasi di Desk

Buka **Tekma MCP Settings** di `/app/tekma-mcp-settings` sebagai System Manager.

| Field | Fungsi dan cara mengisi |
|---|---|
| Enable Tekma MCP | Mengaktifkan konektor setelah konfigurasi dan verifikasi privasi selesai. |
| ERPNext Base URL | Alamat HTTPS site tanpa path, misalnya `https://erp.example.com`. |
| Allowed OAuth Callback URLs | Salin URL callback yang ditampilkan client AI, satu per baris. Path dan garis miring akhir harus sama persis. Wildcard tidak didukung. |
| Allow Dynamic Client Registration | Izinkan client publik mendaftar otomatis dengan callback yang tercantum di atas. |
| Static public clients | Jika registrasi dinamis dimatikan, daftarkan minimal satu client ID beserta callback dalam format JSON. |
| Privacy controls verified | Konfirmasi manual bahwa setiap client dan workspace memenuhi kebijakan privasi di bawah. Periksa kembali setelah mengubah client atau callback. |
| OAuth endpoints | Menampilkan URL koneksi yang dihitung dari Base URL. Salin nilai MCP Server ke client AI. |
| Ignore DocTypes | Satu nama DocType per baris. Daftar awal berisi 62 nama dan dapat diubah atau dikosongkan. |

Contoh **Static public clients** untuk client yang mendukung Authorization Code dengan PKCE S256 tanpa client secret. Ganti ID dan URL sesuai client, lalu daftarkan URL yang sama di **Allowed OAuth Callback URLs**.

```json
{
  "tekma-reader": ["https://client.example.com/oauth/callback"]
}
```

Setelah memeriksa privasi, centang **Privacy controls verified** dan **Enable Tekma MCP**, lalu simpan. Hubungkan client menggunakan OAuth dengan scope `tekma:read`. Setiap pengguna masuk melalui akun ERPNext masing-masing. Periksa akun dan callback pada halaman persetujuan sebelum melanjutkan.

## Hak akses

Semua **System User aktif** dapat terhubung, termasuk System Manager dan Administrator. Guest, Website User, dan akun nonaktif ditolak. Gunakan akun dengan izin minimum.

- **Dokumen** mengikuti izin Read, User Permissions, pemeriksaan per record dan permlevel field. Single, child table dan DocType virtual tidak tersedia untuk akses langsung. Field sensitif dan tipe field tertentu disaring.
- **Laporan** memerlukan izin atas laporan serta Read dan Report pada DocType utama. Hanya Query Report dan Script Report langsung yang didukung. Prepared Report, Report Builder, dan Custom Report tidak didukung.
- **Ignore DocTypes** membatasi akses langsung, field Link dengan target yang diblokir, dan laporan yang menggunakan DocType tersebut sebagai referensi utama. Menghapus `Employee` mengembalikan pemeriksaan ke izin akun. Mengosongkan daftar menghapus semua pengecualian DocType tanpa menambah izin ERPNext.

Laporan kustom dapat mengambil data dari tabel lain. Audit SQL dan kode laporan serta bandingkan hasil dengan Desk menggunakan dua akun dengan izin berbeda. Transaksi baca-saja membatasi koneksi MariaDB yang digunakan tool. Kode laporan masih dapat mengakses jaringan, filesystem, atau koneksi lain.

## Tool MCP

| Tool | Fungsi |
|---|---|
| `site_info` | Memeriksa versi konektor, Frappe, dan mode akses. |
| `list_reports` | Menampilkan laporan yang dapat dijalankan dan filter yang terdaftar. Filter dari JavaScript mungkin tidak terlihat. |
| `run_report` | Menjalankan laporan dengan filter seperti perusahaan dan periode. Paginasi dilakukan setelah laporan dihitung. |
| `list_doctypes` | Menampilkan DocType yang dapat dibaca. |
| `describe_doctype` | Menampilkan nama dan tipe field yang tersedia. |
| `search_documents` | Mencari dokumen berdasarkan filter dan urutan. |
| `get_document` | Membaca satu dokumen berdasarkan nama. |
| `count_documents` | Menghitung dokumen yang memenuhi filter. |
| `aggregate` | Menghitung metrik per kelompok. Nilai desimal dikembalikan sebagai string. |

Untuk analisis penjualan, mulai dengan `list_reports`, lalu jalankan `run_report` dengan perusahaan dan rentang tanggal yang jelas. Cocokkan hasilnya dengan Desk pada akun yang sama.

Untuk membaca dokumen, pilih `fields` dari `describe_doctype`. Tanpa `fields`, pencarian dan pembacaan hanya mengembalikan `name`. Bila `next_start` berisi angka, gunakan angka itu sebagai `start` berikutnya, termasuk pada halaman katalog yang kosong setelah penyaringan izin. Jika jumlah kandidat melampaui `max_scan_rows`, persempit filter agar perhitungan dapat diselesaikan.

## Endpoint untuk contoh domain TEKMA

| Fungsi | URL |
|---|---|
| MCP | https://erp.tekma.id/api/method/tekma_mcp.api.mcp |
| Issuer | https://erp.tekma.id/tekma-mcp |
| Resource metadata | https://erp.tekma.id/.well-known/oauth-protected-resource/api/method/tekma_mcp.api.mcp |
| OAuth metadata | https://erp.tekma.id/.well-known/oauth-authorization-server/tekma-mcp |
| Authorize | https://erp.tekma.id/api/method/tekma_mcp.oauth.authorize |
| Token | https://erp.tekma.id/api/method/tekma_mcp.oauth.token |
| Register | https://erp.tekma.id/api/method/tekma_mcp.oauth.register |
| Revoke | https://erp.tekma.id/api/method/tekma_mcp.oauth.revoke |

Scope tekma:read. Authorization Code + PKCE S256. Token akses berlaku satu jam dan refresh token berotasi dengan masa berlaku 30 hari per penerbitan. Registrasi dinamis berlaku 90 hari. Redis menyimpan status OAuth dan penghitung rate limit. Hapus callback untuk memblokir pemakaian dan refresh token terkait selama callback dihapus. Revoke mencabut token yang diberikan saja. Mencabut refresh token tidak otomatis mencabut access token lain. Perubahan role dan status akun diperiksa ulang pada request. Pengaturan ulang akses dapat membuat token lama yang belum kedaluwarsa berlaku lagi.

## Privasi dan batas teknis

- Penggunaan data TEKMA dibatasi untuk analisis saat ini. Dilarang menyimpan hasil atau turunannya ke memori lintas chat, profil, basis pengetahuan, dataset pelatihan atau evaluasi, fine-tuning dan peningkatan model. Kebijakan dikirim melalui instruksi MCP dan deskripsi tool. Metadata id.tekma/privacy bersifat informatif dan tidak mengaktifkan kontrol platform.
- Matikan Memory serta referensi riwayat percakapan bila tersedia. Verifikasi pengaturan penggunaan data untuk peningkatan model dan kebijakan retensi penyedia. Gunakan workspace yang disetujui perusahaan. Gunakan percakapan sementara bila mendukung konektor dan sesuai kebijakan. Jangan menyamakan memori nonaktif dengan zero retention. Jangan memberi feedback berisi data ERP. Jika penyedia tidak dapat memenuhi persyaratan, jangan aktifkan akses.
- Persetujuan admin adalah konfirmasi manual. Server tidak dapat mengaudit pengaturan internal AI atau membedakan workspace yang memakai callback umum yang sama. Terapkan pembatasan workspace melalui pengelolaan aplikasi di penyedia AI. Tinjau ulang setelah perubahan callback atau client.
- Response menggunakan Cache-Control no-store. Logger aplikasi hanya mencatat nama tool, status dan durasi. Konektor tidak menyimpan hasil untuk percakapan berikutnya. Periksa juga log Frappe, reverse proxy, APM, Redis dan kode laporan. Jangan catat payload, header Authorization atau query OAuth. Data kolom yang diizinkan dikirim ke client tanpa penyamaran otomatis.

## Konfigurasi melalui file

Secara default, Desk mengelola pengaturan. Jika menggunakan [site_config.example.json](site_config.example.json), gabungkan hanya bagian `tekma_mcp` ke `site_config.json`. Jangan menimpa kredensial site. Pengaturan `"configuration_source": "site"` mengalihkan pengaturan dari Desk ke file. Contoh disediakan dalam kondisi nonaktif. Restart Bench setelah mengubah file.

Dalam mode file, menghilangkan kunci `ignore_doctypes` menggunakan 62 nama awal. Nilai `[]` menghapus semua pengecualian. Daftar yang diisi menggantikan seluruh daftar awal.

| Pengaturan | Default | Fungsi |
|---|---|---|
| `max_rows` | 200 | Batas maksimum baris per halaman. |
| `max_scan_rows` | 2000 | Batas kandidat untuk perhitungan dan agregasi. |
| `statement_timeout_seconds` | 15 | Batas waktu setiap pernyataan SQL dalam detik. |
| `requests_per_minute` | 30 | Batas permintaan MCP per akun per menit. |
| `allowed_origins` | `[]` | Daftar Origin yang diterima. Jika kosong, hanya permintaan tanpa header Origin yang diterima. |

## Pembaruan

Cadangkan site dan periksa perubahan lokal sebelum memperbarui. Jalankan dari direktori bench untuk instalasi pada branch `version-15` dengan remote `upstream`. Periksa nama remote menggunakan `git -C apps/tekma_mcp remote -v` dan sesuaikan jika berbeda.

```bash
SITE=erp.example.com
git -C apps/tekma_mcp switch version-15
git -C apps/tekma_mcp pull --ff-only upstream version-15
bench --site "$SITE" migrate
bench build --app tekma_mcp
bench restart
```

Jika berpindah dari konfigurasi lama yang memakai `allowed_roles`, `doctypes` atau `reports`, nonaktifkan konektor terlebih dahulu. Ketiga daftar tersebut tidak lagi digunakan. Tinjau izin ERPNext dan Ignore DocTypes sebelum mengaktifkan kembali. Daftarkan ulang client dinamis dan hubungkan kembali OAuth jika token lama tidak berlaku.

## Pengujian dan pemecahan masalah

Jalankan tes lokal dari direktori repositori aplikasi.

```bash
python -m compileall -q tekma_mcp tests
python -m unittest discover -s tests -v
```

Tes lokal menggunakan simulasi Frappe. Di staging, uji login, refresh token, pencabutan callback, perubahan izin, dan pembatasan perusahaan dengan MariaDB dan Redis.

| Gejala | Pemeriksaan |
|---|---|
| HTTP 405 saat membuka URL MCP di browser | Endpoint MCP menerima POST JSON. Gunakan client MCP. |
| HTTP 503 | Periksa Enable Tekma MCP, Privacy controls verified, dan sumber konfigurasi. |
| HTTP 403 dengan pesan Origin denied | Cocokkan header Origin dengan `allowed_origins`. |
| HTTP 429 | Tunggu hingga jendela batas permintaan berikutnya. |
| Laporan tidak muncul | Periksa tipe laporan, izin akun, Ignore DocTypes, dan halaman berikutnya. |

## Lisensi

[MIT](LICENSE)
