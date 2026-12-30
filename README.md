# Tekma MCP

Versi 15.2.1 untuk Frappe dan ERPNext version-15 dengan MariaDB. Konektor MCP Streamable HTTP ini menyediakan sembilan tool baca. Tidak ada tool transaksi, pengiriman email, unggah file, scheduler, perubahan permission, atau eksekusi method bebas. Pengaturan Desk hanya bisa dikelola oleh System Manager melalui Frappe.

## Instalasi di staging

Ekstrak ZIP. Dari direktori hasil ekstraksi, jika belum ada repositori Git, jalankan perintah berikut dengan identitas Git yang sudah dikonfigurasi.

```bash
git init -b version-15
git add .
git commit -m "Tekma MCP v15.2.1"
```

Di direktori bench v15, gunakan path absolut ke repositori lokal tersebut atau URL Git milik Anda.

```bash
bench get-app --branch version-15 /absolute/path/to/tekma_mcp
bench --site SITE install-app tekma_mcp
bench --site SITE migrate
bench build --app tekma_mcp
bench restart
```

Ganti SITE dengan nama site staging. Gunakan Frappe v15 terbaru yang telah diuji untuk instalasi Anda. Aplikasi memerlukan Redis dan MariaDB dengan dukungan READ ONLY serta max_statement_time. Pastikan reverse proxy mengarahkan path /.well-known/ yang tercantum di bawah ke Frappe dan meneruskan header Authorization.

## Setup OAuth di Desk

1. Semua System User aktif dapat menghubungkan MCP, termasuk System Manager dan Administrator. Guest, Website User dan akun nonaktif ditolak. Gunakan akun dengan kewenangan minimum. Kelola Read, Report dan User Permissions di ERPNext.
2. Sebagai System Manager, cari **Tekma MCP Settings** di Desk atau buka /app/tekma-mcp-settings. Isi ERPNext Base URL, misalnya https://erp.tekma.id tanpa path.
3. Di client AI, gunakan OAuth dengan URL MCP dari Connection details. Salin callback HTTPS yang ditampilkan oleh client ke Allowed OAuth Callback URLs, satu per baris. Gunakan URL persis, termasuk path dan trailing slash. Contoh ChatGPT bila sesuai dengan yang ditampilkan adalah https://chatgpt.com/connector_platform_oauth_redirect. Jika aplikasi menampilkan URL dengan ID khusus, gunakan URL tersebut. Jangan memasukkan URL MCP sebagai callback.
4. Untuk client publik yang mendaftar otomatis, centang Allow Dynamic Client Registration. Untuk client statis, isi Static public clients dengan objek JSON yang memetakan client ID ke daftar callback, misalnya {"tekma-reader":["https://chatgpt.com/connector_platform_oauth_redirect"]}. Static client harus mendukung PKCE tanpa secret. Jangan memasukkan API key ERPNext. Server ini tidak mendukung client_secret_basic, client_secret_post atau CIMD.
5. Ignore DocTypes berisi 62 nama awal. Edit satu nama per baris dan simpan. Hapus Employee untuk mengembalikan pemeriksaan ke izin akun OAuth. Kosongkan seluruh kolom untuk meniadakan semua pengecualian DocType. Penghapusan tidak memberikan hak baru di ERPNext.
6. Periksa kontrol privasi pada semua workspace dan client yang menggunakan callback tersebut. Setelah terverifikasi, centang Privacy controls verified dan Enable Tekma MCP lalu simpan. Jika kontrol tidak dapat diverifikasi, biarkan konektor nonaktif.
7. Hubungkan ulang client, login ERPNext dengan akun masing-masing dan periksa identitas serta callback di layar consent. Jangan membagikan koneksi satu pengguna kepada pengguna lain. Uji list_reports, kemudian cocokkan hasil run_report dengan Desk menggunakan akun, company dan tanggal yang sama.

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
- Hak baca mengikuti akun OAuth. Dokumen melewati get_list, pemeriksaan per record dan permlevel. Laporan memerlukan izin laporan serta Read dan Report pada DocType utama. Ignore DocTypes memblokir akses langsung, field Link bertipe jelas ke DocType terblokir, serta laporan dengan referensi utama terblokir. SQL, teks, alias dan kode laporan dapat menampilkan data dari tabel lain. Audit sumber dan batasan baris tiap laporan dengan dua akun sebelum aktivasi. Transaksi read-only tidak mengisolasi jaringan, filesystem atau koneksi lain yang dibuat kode laporan.
- Hanya Query Report dan Script Report langsung yang didukung. Prepared Report, Report Builder dan wrapper Custom Report ditolak. Paginasi laporan dilakukan setelah komputasi. Atur timeout dan pembatasan request di proxy.

## Konfigurasi dan tools

Desk menjadi sumber konfigurasi default. Untuk instalasi yang dikelola sepenuhnya melalui file, gabungkan hanya kunci tekma_mcp dari site_config.example.json ke site_config.json yang sudah ada. Dengan configuration_source bernilai site, pengaturan Desk diabaikan. Contoh file nonaktif dan privacy_verified=false. Jangan menimpa kredensial site. Restart setelah perubahan file. Batas opsional di site_config juga berlaku dalam mode Desk, yaitu max_rows (200), max_scan_rows (2000), statement_timeout_seconds (15), requests_per_minute (30) dan allowed_origins (kosong, request tanpa Origin diterima).

## Ignore DocTypes

Dalam mode site, kunci ignore_doctypes yang tidak ada menggunakan daftar awal. Array kosong [] meniadakan pengecualian. Daftar yang diisi menggantikan seluruh nilai awal. Lihat site_config.example.json untuk memulihkan nilai awal. Dalam mode Desk gunakan Tekma MCP Settings. Saat upgrade dari 15.2.0, tinjau daftar tersimpan karena hanya isi aktual daftar yang akan berlaku. Pembatasan tipe dokumen dan field serta mode baca tetap berlaku.

Katalog menggunakan next_start berdasarkan posisi sebelum penyaringan izin. Lanjutkan hingga next_start kosong meski satu halaman tidak berisi hasil. Gunakan describe_doctype untuk memilih fields. Tanpa fields, pencarian dan pembacaan dokumen hanya mengembalikan name. Single, child table dan DocType virtual tidak tersedia. Filter laporan dari JavaScript mungkin tidak muncul di list_reports.

Tool tersedia meliputi site_info, list_reports, run_report, list_doctypes, describe_doctype, search_documents, get_document, count_documents dan aggregate. Filter dokumen mendukung objek atau daftar [field,operator,value]. Agregasi menggunakan nilai desimal dalam string dan menolak perhitungan parsial di atas max_scan_rows. Periksa next_start sebelum menarik kesimpulan.

## Migrasi dan pengujian

Upgrade dari 15.1 memperluas cakupan data. Nonaktifkan MCP terlebih dahulu, pasang kode baru, jalankan bench --site SITE migrate, bench build --app tekma_mcp dan bench restart. Konfigurasi lama allowed_roles, doctypes dan reports tidak digunakan. Tinjau Ignore DocTypes dan izin ERPNext sebelum mengaktifkan kembali. Token lama tidak berlaku di versi ini. Daftarkan ulang client dinamis dan hubungkan kembali OAuth. Jika app lain masih terpasang, nonaktifkan konektornya secara terpisah.

```bash
python -m compileall -q tekma_mcp tests
python -m unittest discover -s tests -v
```

Tes lokal menggunakan simulasi Frappe. Verifikasi di staging dengan MariaDB, Redis, login OAuth, refresh, penolakan token pada REST umum, perubahan role, pencabutan callback, pembatasan data per company dan perbandingan hasil terhadap Desk. Gunakan konektor tanpa akses produksi sampai verifikasi selesai.

Referensi: https://developers.openai.com/plugins/build/auth dan https://help.openai.com/en/articles/9295112-memory-faq-business-version
