# HP Send: HP DesignJet T1600 için doğrudan yazdırma aracı

HP Click'e benzer, küçük bir yazdırma programı. PDF, JPEG, TIFF, HP-GL/2 (.plt) dosyalarını
**HP Click'i ve Windows sürücüsünü kullanmadan**, ağ üzerinden doğrudan yazıcıya gönderir
(RAW TCP 9100 veya LPR 515). HP Click'in gönderim öncesi yaptığı sarf malzemesi (kartuş)
kontrolü bu programda **yok**.

> **Önemli:** Bu program yalnızca *bilgisayar tarafındaki* engeli aşar. Yazıcının kendi
> yazılımı (firmware) orijinal olmayan kartuşla yazdırmayı reddediyorsa hiçbir bilgisayar
> programı bunu aşamaz. Hangisi olduğunu aşağıdaki "Test adımları" ile 5 dakikada anlarsınız.

## Kurulum (Windows)

1. Python 3.9+ kurulu olmalı (bilgisayarınızda Anaconda var, o da olur).
2. Bu klasörde komut satırı açıp:
   ```
   pip install -r requirements.txt
   ```
3. Pencereli arayüz için `baslat.bat` dosyasına çift tıklayın (ya da `python -m hpsend gui`).

## Test adımları (yazıcıyla aynı ağdaki bilgisayarda)

Yazıcının IP adresini ön panelden öğrenin (Ağ simgesi → IP). Aşağıda `192.168.1.50` örnektir.

1. **Yazıcı ne diyor?** Hiçbir şey yazdırmaz, sadece durum okur:
   ```
   python -m hpsend status 192.168.1.50
   ```
   Çıktıyı bize gönderin. Kartuşların yazıcı tarafından nasıl görüldüğü burada çıkar.
2. **Küçük bir JPEG gönderin** (tüm T1600 modelleri JPEG'i doğrudan basar):
   ```
   python -m hpsend send 192.168.1.50 deneme.jpg
   ```
3. **PDF gönderin:**
   ```
   python -m hpsend send 192.168.1.50 plan.pdf
   ```
   Program PDF'i sayfa sayfa 300 dpi JPEG'e çevirip gönderir. Yazıcınız **PostScript**
   modeliyse (ön panel/etikette "PostScript" yazar) PDF'i aynen göndermek için `--ps` ekleyin.

**Sonucu yorumlama**

| Ne oldu | Anlamı |
|---|---|
| Kağıt çıktı | Engel HP Click'teydi. Bu programla yazdırmaya devam edebilirsiniz. |
| Yazıcı ekranında kartuş uyarısı + "Devam / Continue" seçeneği | Engel yazıcıda ama onaylanabilir. Ön panelden onaylayın, sonra tekrar deneyin. |
| İş ekrana hiç gelmiyor ya da yazıcı kartuşu reddediyor | Engel yazıcının firmware'inde. Yazılımla aşılmaz; aşağıya bakın. |

İş yazıcıya ulaşıyor ama kağıt çıkmıyorsa diğer formatları deneyin:
```
python -m hpsend send 192.168.1.50 plan.pdf --raster tiff
python -m hpsend send 192.168.1.50 plan.pdf --raster rtl     (deneysel, HP-GL/2 + HP-RTL)
python -m hpsend send 192.168.1.50 plan.pdf --protocol lpr
```

## Diğer seçenekler

```
--copies 3          kopya sayısı
--pages 1,3-5       sadece bu sayfalar
--dpi 600           raster çözünürlüğü (150/200/300/600)
-o is.prn           yazıcıya göndermek yerine iş dosyasını diske yaz (inceleme için)
--pjl on|off        PJL başlığını zorla aç/kapat
```

## Engel yazıcıdaysa yapılabilecekler

- Ön panelde kartuş uyarısı çıktığında "devam et / kabul et" seçeneğini arayın.
- Yazıcının Embedded Web Server sayfasında (tarayıcıda `https://<IP>`) sarf malzemesi
  veya güvenlik ayarlarında "kartuş koruması / cartridge policy" benzeri bir ayar varsa kapatın.
- Otomatik firmware güncellemesini kapatın (yeni sürümler kontrolü sıkılaştırabilir).
- Yazdırmanın Windows HP T1600 sürücüsüyle (Acrobat'tan "Yazdır") çalışıp çalışmadığını deneyin.
- Bu da olmazsa uyumlu kartuş satıcısından güncel çipli kartuş isteyin.

## Geliştirici

```
pip install -r requirements.txt pytest
python -m pytest -q
```
Bu repoya HP'ye ait yazılım (HP Click, sürücü vb.) eklenmez.
