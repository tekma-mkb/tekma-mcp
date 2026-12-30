# Tekma MCP · version-15

Konektor Model Context Protocol (MCP) untuk analisis laporan dan dokumen **Frappe / ERPNext v15**. Gunakan branch `version-15` untuk instalasi dan pembaruan.

31 tool tersedia untuk membaca data sesuai izin akun OAuth. Konektor tidak menyediakan tool untuk membuat, mengubah, menghapus, atau menyetujui transaksi.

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
| Allow Dynamic Client Registration | Default aktif untuk instalasi baru. Client mendaftar otomatis dengan callback yang disetujui. Periksa nilai tersimpan setelah migrate. |
| Allowed CIMD Metadata URLs | URL HTTPS persis dari Client ID Metadata Document, satu per baris, tanpa query. Kosong menonaktifkan CIMD. |
| Allow OAuth Client Secret (POST) | Opsional, default nonaktif. DCR boleh meminta client_secret_post; PKCE tetap wajib. |
| Enable Root Discovery Aliases | Opsional, default nonaktif. Redirect metadata root ke path canonical Tekma hanya jika tidak ada konflik OAuth site. |
| Static public clients | Jika DCR dan CIMD dimatikan, daftarkan minimal satu client ID beserta callback dalam format JSON. |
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

## OAuth discovery dan bantuan

Buka halaman bantuan di `https://erp.example.com/tekma-mcp` untuk memilih Tekma MCP for ChatGPT atau melihat status Coming soon untuk Claude, serta panduan koneksi, penggunaan, status OAuth, dan unduhan source ZIP branch version-15. Logo TEKMA tersedia di `/assets/tekma_mcp/images/tekma-mcp.png` (512 × 512) untuk pengaturan ikon konektor. Logo juga disertakan dalam widget dashboard tanpa permintaan jaringan tambahan. Metadata MCP versi 2025-11-25 menyertakan ikon, jika client mendukungnya. Claude belum diaktifkan atau diuji.

- URL kanonik metadata tetap `/.well-known/oauth-authorization-server/tekma-mcp`. Website redirects menyediakan fallback v15 menuju endpoint publik `/api/method/tekma_mcp.oauth.authorization_server` dan `/api/method/tekma_mcp.oauth.protected_resource`. Aktifkan root aliases hanya setelah memastikan tidak ada aplikasi lain yang menggunakan metadata di root. Jangan mengubah issuer atau scope.
- Untuk DCR, centang Allow Dynamic Client Registration, simpan dan periksa `registration_endpoint` pada metadata. DCR default aktif pada instalasi baru atau saat kunci konfigurasi site tidak ada. Nilai false yang sudah tersimpan tetap dihormati.
- Untuk CIMD, salin URL Client ID Metadata Document persis dari client ke Allowed CIMD Metadata URLs. Tambahkan redirect URI yang sesuai ke callback allowlist, verifikasi kembali privasi dan simpan. Setelah itu metadata menampilkan `client_id_metadata_document_supported: true`. Tekma mengambil dokumen JSON HTTPS hanya pada authorize setelah login. Alamat tujuan harus publik, koneksi dipasangkan dengan IP hasil resolusi DNS, TLS diverifikasi, redirect HTTP ditolak. Hanya public client dengan auth method none. Jika metadata ChatGPT menawarkan beberapa metode, Tekma memilih none dari daftar metode yang tersedia. Redis menyimpan callback yang lolos allowlist selama 90 hari; dokumen direvalidasi setiap consent baru. Hapus URL atau callback untuk memblokir token terkait. Perubahan metadata eksternal berlaku saat otorisasi ulang, atau segera cabut URL/callback lokal jika diperlukan.
- Client secret opsional untuk DCR menggunakan `client_secret_post`, bukan API key Frappe. Secret acak dikirim sekali saat registrasi dan hanya hash yang disimpan. Basic Auth dan private_key_jwt tidak didukung. Matikan opsi untuk menolak client tersebut. Client statis tetap public client.
- `/api/method/tekma_mcp.oauth.status` mengembalikan metadata status publik tanpa data bisnis. Endpoint status dan metadata tidak membutuhkan OAuth token.

## Hak akses

Semua **System User aktif** dapat terhubung, termasuk System Manager dan Administrator. Guest, Website User, dan akun nonaktif ditolak. Gunakan akun dengan izin minimum.

- **Dokumen** mengikuti izin Read, User Permissions, pemeriksaan per record dan permlevel field. Single, child table dan DocType virtual tidak tersedia untuk akses langsung. Field sensitif dan tipe field tertentu disaring.
- **Laporan** memerlukan izin atas laporan serta Read dan Report pada DocType utama. Hanya Query Report dan Script Report langsung yang didukung. Prepared Report, Report Builder, dan Custom Report tidak didukung.
- **Ignore DocTypes** membatasi akses langsung, field Link dengan target yang diblokir, dan laporan yang menggunakan DocType tersebut sebagai referensi utama. Menghapus `Employee` mengembalikan pemeriksaan ke izin akun. Mengosongkan daftar menghapus semua pengecualian DocType tanpa menambah izin ERPNext.

Laporan kustom dapat mengambil data dari tabel lain. Audit SQL dan kode laporan serta bandingkan hasil dengan Desk menggunakan dua akun dengan izin berbeda. Transaksi baca-saja membatasi koneksi MariaDB yang digunakan tool. Kode laporan masih dapat mengakses jaringan, filesystem, atau koneksi lain.

## Dashboard penjualan di ChatGPT

Setelah memperbarui aplikasi, lakukan restart Bench dan segarkan daftar tool konektor di ChatGPT. Jika perlu, hubungkan kembali akun OAuth. Gunakan endpoint MCP yang sama, tanpa server tambahan. Periksa bahwa `sales_dashboard` muncul. Contoh permintaan di ChatGPT dengan konektor Tekma aktif:

> Buka dashboard penjualan Tekma untuk 1–30 November 2026. Kecualikan pelanggan yang ditangani Sales Person Rina.

1. Pilih satu perusahaan. Jika hanya ada satu pilihan, dashboard langsung menggunakan perusahaan itu. Rentang awal adalah tanggal 1 bulan berjalan sampai hari ini menurut site.
2. Atur **Dari** dan **Sampai** (keduanya inklusif). Isi **Customer** dengan ID persis atau pilih dari daftar hasil. Klik nama pelanggan pada tabel untuk melihat rinciannya. Kosongkan Customer untuk kembali ke semua pelanggan tanpa mengubah pengecualian.
3. Buka **Kecualikan sales** dan pilih maksimal 50 Sales Person. Klik **Selesai**, lalu **Terapkan**. Tombol **Semua pelanggan** menghapus kedua filter pelanggan dan sales, dengan perusahaan dan tanggal tetap.
4. Lihat penjualan neto dalam mata uang perusahaan, jumlah faktur, pelanggan unik, dan peringkat pelanggan. Pilih batang untuk membaca nilai. Tren harian berubah menjadi bulanan untuk rentang lebih dari 62 hari. Grafik hanya menampilkan periode bertransaksi.

Perhitungan menggunakan jumlah `base_net_total` sebelum pajak dari **Sales Invoice** dengan `docstatus = 1` menurut `posting_date`. Nilai retur ikut dihitung sesuai tandanya. Jumlah faktur termasuk dokumen retur. Pengecualian memakai **Customer → Sales Team saat ini**. Jika Rina dan Dedi menangani pelanggan yang sama, memilih Rina saja mengeluarkan semua faktur pelanggan itu. Perubahan penugasan dapat mengubah hasil periode lampau. Pembagian komisi dan tim pada faktur tidak digunakan.

Dashboard memerlukan izin Read pada Company, Customer dan Sales Invoice beserta field terkait. Hanya faktur dan Customer yang dapat dibaca akun yang dihitung. Jika tidak bisa membaca Sales Person atau tabel Sales Team, opsi pengecualian disembunyikan dan permintaan dengan pengecualian ditolak. Ignore DocTypes berlaku. Batas `max_scan_rows` berlaku pada setiap pemindaian. Persempit tanggal atau masukkan ID Customer jika periode terlalu besar.

Widget dimuat dari `ui://tekma/sales-v1.html` melalui MCP Apps. Interaksi filter memanggil kembali `sales_dashboard` melalui host. Server memeriksa izin pada setiap permintaan. Ringkasan dan filter ada di `structuredContent`. Tabel pelanggan dan pilihan filter dikirim melalui `_meta.dashboard` ke host. Widget tidak memakai penyimpanan browser, CDN, atau API eksternal. Kebijakan penyimpanan host tetap perlu diverifikasi.

Contoh argumen tool untuk pengujian dengan ID yang sesuai dengan data site:

```json
{
  "company": "PT Contoh",
  "from_date": "2026-11-01",
  "to_date": "2026-11-30",
  "customer": "CUST-0001",
  "exclude_sales_person": ["Rina", "Dedi"]
}
```

## Tool MCP

| Tool | Fungsi |
|---|---|
| `sales_dashboard` | Membuka dashboard interaktif penjualan di ChatGPT. |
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

## Tool baca tambahan

Implementasi mengambil inspirasi dari Frappe MCP dengan schema dan pemeriksaan izin Tekma sendiri. Ini bukan salinan seluruh registry referensi. Semua tool menggunakan guard read-only yang sama. Tidak ada penjadwalan, action, penyimpanan, pengiriman file, atau metode arbitrer.

| Tool | Fungsi |
|---|---|
| `compare_periods` | Bandingkan metrik dan kelompok dari dua periode dengan field tanggal. Gunakan satu satuan/mata uang. |
| `global_search`, `match_masters` | Cari sebagian ID dokumen yang dapat dibaca. Master dibatasi jenis yang didukung. |
| `customer_360` | Profil ID pelanggan, ringkasan penjualan, dan daftar faktur submitted. |
| `overdue_purchase_orders` | Purchase Order yang belum diterima seluruhnya dan melewati schedule_date. |
| `crm_pipeline`, `support_queue` | Daftar Opportunity ERPNext yang terbuka dan Issue sesuai permission. |
| `hr_overview`, `find_users` | Jumlah Employee aktif per departemen dan pencarian User; default Ignore DocTypes menolak akses. |
| `receivables_summary`, `payables_summary` | Native Accounts Receivable/Payable Summary. |
| `cash_flow`, `balance_sheet`, `profit_and_loss`, `general_ledger`, `trial_balance` | Native laporan keuangan. |
| `stock_balance`, `stock_ledger`, `stock_reorder` | Stock Balance, Stock Ledger, dan Item Shortage Report. |
| `gross_profit`, `bank_reconciliation_report` | Native Gross Profit dan Bank Reconciliation Statement, tanpa tindakan rekonsiliasi. |

Untuk shortcut native, isi `filters` sesuai report ERPNext, misalnya company dan rentang tanggal yang dibutuhkan. `limit` dan `start` mengikuti paginasi. Laporan yang dinonaktifkan, tidak tersedia, prepared, atau tidak diizinkan akan ditolak. Laporan script harus tetap diaudit. Fungsi diagnostik khusus referensi (misalnya three-way match, rekonsiliasi lintas ledger, payroll/tax explanation, laporan terjadwal, dan docs lookup eksternal) belum dipindahkan; gunakan laporan native atau tool generik bila sesuai.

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
| Help | https://erp.tekma.id/tekma-mcp |
| Status | https://erp.tekma.id/api/method/tekma_mcp.oauth.status |
| Revoke | https://erp.tekma.id/api/method/tekma_mcp.oauth.revoke |

Scope tekma:read. Authorization Code + PKCE S256. Token akses berlaku satu jam dan refresh token berotasi dengan masa berlaku 30 hari per penerbitan. Registrasi dinamis berlaku 90 hari. Redis menyimpan status OAuth dan penghitung rate limit. Hapus callback untuk memblokir pemakaian dan refresh token terkait selama callback dihapus. Revoke mencabut token yang diberikan saja. Mencabut refresh token tidak otomatis mencabut access token lain. Perubahan role dan status akun diperiksa ulang pada request. Pengaturan ulang akses dapat membuat token lama yang belum kedaluwarsa berlaku lagi.

## Diagnostik discovery OAuth

Metadata resource dan authorization server tersedia tanpa login, termasuk ketika MCP belum diaktifkan. Ini hanya mengumumkan kapabilitas; registrasi, authorize dan akses MCP tetap mengikuti aktivasi serta verifikasi privasi.

Di **Tekma MCP Settings → Connection details**, simpan konfigurasi lalu klik **Periksa discovery OAuth**. Pemeriksaan tanpa cookie login memvalidasi JSON, issuer dan resource pada URL canonical serta mencoba endpoint API fallback jika canonical gagal. Respons 403, HTML atau kegagalan jaringan mengarah pada pemeriksaan proxy/WAF/routing; hasil browser tidak membuktikan bahwa jaringan penyedia AI dapat mengakses site.

Endpoint **Connection Status** menampilkan kesiapan, alasan konfigurasi belum lengkap, DCR advertised/available, alasan CIMD nonaktif, dan URL discovery. Endpoint ini tidak mengembalikan callback, client secret atau token. `external_reachability: not_checked` berarti server tidak melakukan probe jaringan sendiri.

Jika client tidak menemukan DCR, isi Registration URL dengan endpoint Register di atas. Pastikan callback sama persis dengan yang ditampilkan client, termasuk seluruh path. CIMD opsional jika memakai DCR. Muat ulang atau buat ulang konektor untuk memperbarui metadata tersimpan.

**Enable Root Discovery Aliases** melayani JSON langsung pada `/.well-known/oauth-authorization-server` dan `/.well-known/oauth-protected-resource`. Opsi tetap nonaktif secara default untuk menghindari benturan dengan OAuth aplikasi lain. Issuer canonical tetap `/tekma-mcp`; root aliases tidak mengganti issuer.

## Privasi dan batas teknis

- Penggunaan data TEKMA dibatasi untuk analisis saat ini. Dilarang menyimpan hasil atau turunannya ke memori lintas chat, profil, basis pengetahuan, dataset pelatihan atau evaluasi, fine-tuning dan peningkatan model. Kebijakan dikirim melalui instruksi MCP dan deskripsi tool. Metadata id.tekma/privacy bersifat informatif dan tidak mengaktifkan kontrol platform.
- Matikan Memory serta referensi riwayat percakapan bila tersedia. Verifikasi pengaturan penggunaan data untuk peningkatan model dan kebijakan retensi penyedia. Gunakan workspace yang disetujui perusahaan. Gunakan percakapan sementara bila mendukung konektor dan sesuai kebijakan. Jangan menyamakan memori nonaktif dengan zero retention. Jangan memberi feedback berisi data ERP. Jika penyedia tidak dapat memenuhi persyaratan, jangan aktifkan akses.
- Persetujuan admin adalah konfirmasi manual. Server tidak dapat mengaudit pengaturan internal AI atau membedakan workspace yang memakai callback umum yang sama. Terapkan pembatasan workspace melalui pengelolaan aplikasi di penyedia AI. Tinjau ulang setelah perubahan callback atau client.
- Response menggunakan Cache-Control no-store. Logger aplikasi hanya mencatat nama tool, status dan durasi. Konektor tidak menyimpan hasil untuk percakapan berikutnya. Periksa juga log Frappe, reverse proxy, APM, Redis dan kode laporan. Jangan catat payload, header Authorization atau query OAuth. Data kolom yang diizinkan dikirim ke client tanpa penyamaran otomatis.

## Konfigurasi dan batas bawaan

Konfigurasi dikelola melalui **Tekma MCP Settings** di Desk.

Ignore DocTypes menggunakan 62 nama awal. Kosongkan field untuk menghapus semua pengecualian. Batas berikut merupakan nilai bawaan internal aplikasi.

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
node tests/widget.cjs
```

Tes lokal menggunakan simulasi Frappe dan host MCP Apps. Untuk pengujian browser opsional, gunakan Python dengan Playwright dan Chromium terpasang lalu jalankan `python tests/browser_sales.py`. Gunakan variabel `CHROMIUM_PATH` bila perlu. Di staging, uji login, refresh token, pencabutan callback, perubahan izin, dan pembatasan perusahaan dengan MariaDB dan Redis.

| Gejala | Pemeriksaan |
|---|---|
| HTTP 405 saat membuka URL MCP di browser | Endpoint MCP menerima POST JSON. Gunakan client MCP. |
| HTTP 503 | Periksa Enable Tekma MCP, Privacy controls verified, dan sumber konfigurasi. |
| HTTP 403 dengan pesan Origin denied | Cocokkan header Origin dengan `allowed_origins`. |
| HTTP 429 | Tunggu hingga jendela batas permintaan berikutnya. |
| Laporan tidak muncul | Periksa tipe laporan, izin akun, Ignore DocTypes, dan halaman berikutnya. |

## Lisensi

[MIT](LICENSE)
