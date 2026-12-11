# PlotSend: HP DesignJet T1600 için sürükle-bırak yazdırma programı

HP Click'e benzer şekilde çalışan bağımsız bir yazdırma programı. PDF, JPEG, TIFF, PNG ve
HP-GL/2 (.plt) dosyalarını **HP Click'i ve Windows sürücüsünü kullanmadan**, ağ üzerinden doğrudan
yazıcıya gönderir (RAW TCP 9100 veya LPR 515). HP Click'in gönderimden önce yaptığı sarf malzemesi
(kartuş) kontrolü bu programda **yok**. PlotSend HP'ye ait değildir ve HP tarafından onaylanmamıştır.

> **Önemli:** Bu program yalnızca *bilgisayar tarafındaki* engeli aşar. Yazıcının kendi
> yazılımı (firmware) orijinal olmayan kartuşla yazdırmayı reddediyorsa hiçbir bilgisayar
> programı bunu aşamaz. Hangisi olduğunu aşağıdaki "Test adımları" ile 5 dakikada anlarsınız.

## Özellikler

- Dosyaları pencereye sürükle-bırak, çok sayfalı PDF desteği, sayfa bazında seç/çıkar
- Rulo üzerinde canlı önizleme ve tahmini kâğıt uzunluğu
- Kâğıt kaynağı: Otomatik / Rulo 1 / Rulo 2 (çift rulolu T1600dr), otomatik kesme açık/kapalı
- Rulo genişliği (36", 24", A0, A1, özel), kenar boşluğu
- Sayfa boyutu: A5, A4, A3, A2, A1, A0 (ve B1, B2, ARCH D/E). İçerik oranı bozulmadan seçilen boyuta ölçeklenir
- Ölçek: orijinal, rulo genişliğine sığdır, yüzde; otomatik döndürme
- Kâğıt tasarrufu (sayfaları yan yana dizme / nesting) ve kesim çizgileri
- Kopya sayısı, kalite (150/300/600 dpi), renkli veya gri tonlamalı
- Ağdaki yazıcıyı otomatik bulma, mürekkep seviyeleri (yazıcı destekliyorsa), yazıcı durum raporu
- Yazdırma geçmişi, Windows'ta sağ tık > "PlotSend ile yazdır"
- İki gönderim yöntemi: **doğrudan ağ** (IP adresi) veya **Windows sürücüsü** (listede "Windows: ..." ile
  başlayan yazıcılar). Sürücü yönteminde kâğıt türü, baskı kalitesi ve rulo ayarları "Sürücü ayarları"
  düğmesiyle açılan sürücünün kendi penceresinden yapılır.

## Kurulum

[Releases](../../releases) sayfasından `PlotSend-Kurulum.exe` dosyasını indirip kurun. Python
gerekmez. Kurulmadan çalıştırmak için `PlotSend.exe` dosyasını kullanabilirsiniz.

## Kaynak koddan çalıştırma (geliştiriciler için)


1. Python 3.9+ kurulu olmalı (bilgisayarınızda Anaconda var, o da olur).
2. Bu klasörde komut satırı açıp:
   ```
   pip install -r requirements.txt
   ```
3. Pencereli arayüz için `baslat.bat` dosyasına çift tıklayın (ya da `python -m hpsend gui`).
   Komut satırı (aşağıdaki örnekler) kurulumla gelen `plotsend-cli.exe` ile de aynı şekilde çalışır.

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
--roll 24 in (610 mm) | 914.4   rulo genişliği
--page-size A3      standart sayfa boyutuna ölçekle (A5..A0)
--fit-width         rulo genişliğine sığdır
--scale 50          yüzde ölçek
--nest              sayfaları yan yana diz (kâğıt tasarrufu)
--cut-lines         kesim çizgileri
--gray              siyah-beyaz (gri tonlamalı)
--roll-source roll1|roll2|auto  kâğıt kaynağı
--cutter on|off     otomatik kesme
--no-pjl            rulo/renk/kesme komutlarını gönderme
--pages 1,3-5       sadece bu sayfalar
--dpi 600           raster çözünürlüğü (150/200/300/600)
-o is.prn           yazıcıya göndermek yerine iş dosyasını diske yaz (inceleme için)
```

Rulo seçimi, renk modu ve kesme yazıcıya PJL komutlarıyla (`MEDIASOURCE`, `RENDERMODE`,
`CUTTER`) iletilir. Bu komutlar HP DesignJet PJL belgelerinden alınmıştır ancak T1600'de henüz
doğrulanmamıştır. Rulo seçimi işe yaramazsa veya baskı hiç çıkmazsa "Gelişmiş ayarlar"dan
"Rulo/renk/kesme komutlarını yazıcıya gönder" kutusunu kapatıp tekrar deneyin.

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
