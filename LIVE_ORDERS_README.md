# ABIDES Live Order Enhancement

Bu güncelleme ABIDES simülasyonuna aşağıdaki özellikleri ekler:

## Yeni Özellikler

### 1. OUCH Mesaj Loglama
- **Dosya**: `ouch_messages.log`
- **İçerik**: Agentlardan Exchange'e gönderilen emirler (TCP protokolü)
- **Format**: Timestamp | Sender | Recipient | MessageType | Order Details

### 2. Gelişmiş PCAP Dosyası
- **Dosya**: `market_data.pcap`
- **İçerik**: 
  - ITCH mesajları (UDP paketleri) - Exchange'den Agentlara
  - OUCH mesajları (TCP paketleri) - Agentlardan Exchange'e
- **Analiz**: Wireshark veya tcpdump ile analiz edilebilir

### 3. Canlı Emir Gönderme
Simülasyon sırasında gerçek zamanlı emir gönderebilirsiniz:

#### Komutlar:
- `BUY <symbol> <quantity> <price>` - Alış emri gönder
- `SELL <symbol> <quantity> <price>` - Satış emri gönder  
- `CANCEL <order_id>` - Emir iptal et
- `STATUS` - Piyasa durumunu göster
- `QUIT` - Simülasyonu sonlandır

#### Örnek Kullanım:
```
BUY JPM 100 150.50
SELL JPM 50 151.00
STATUS
CANCEL 1000001
```

### 4. Gelişmiş Log Dosyaları
- **all_orders.log**: Tüm emir aktiviteleri (agentlar + kullanıcı)
- **itch_messages.log**: Exchange'den agentlara ITCH mesajları
- **ouch_messages.log**: Agentlardan Exchange'e OUCH mesajları

## Kullanım

### Manuel Kullanım
```bash
python abides.py -c enhanced_zi -t JPM -d 20190628 -l my_log -v
```

Simülasyon başladıktan sonra komutları yazabilirsiniz.

### Otomatik Test
```bash
python test_live_orders.py
```

Bu script otomatik olarak test komutları gönderir ve sonuçları gösterir.

## Dosya Yapısı

```
log/
└── your_log_directory/
    ├── all_orders.log          # Tüm emir aktiviteleri
    ├── itch_messages.log       # ITCH mesajları (UDP)
    ├── ouch_messages.log       # OUCH mesajları (TCP)
    ├── market_data.pcap        # ITCH + OUCH paketleri
    └── [diğer ABIDES logları]
```

## Teknik Detaylar

### OUCH Protokolü
- TCP tabanlı emir gönderme protokolü
- Gerçek zamanlı emir işleme
- Order ID tracking
- Cancel order desteği

### ITCH Protokolü  
- UDP tabanlı market data protokolü
- MoldUDP64 formatında paketleme
- Heartbeat ve seconds message desteği

### PCAP Formatı
- Ethernet + IP + UDP/TCP + Payload
- Gerçekçi network paket simülasyonu
- Wireshark uyumlu format

## Örnekler

### Emir Gönderme
```python
# Simülasyon sırasında
BUY JPM 100 150.50    # 100 JPM hissesi 150.50'den al
SELL JPM 50 151.00    # 50 JPM hissesi 151.00'dan sat
```

### Durum Kontrolü
```python
STATUS                # Mevcut piyasa durumunu göster
```

### Emir İptali
```python
CANCEL 1000001       # Order ID 1000001'i iptal et
```

## Sorun Giderme

### Simülasyon Çalışmıyor
- Python 3.7+ kullandığınızdan emin olun
- Gerekli paketlerin yüklü olduğunu kontrol edin
- Log dizininin yazılabilir olduğunu kontrol edin

### Komutlar Çalışmıyor
- Komutları simülasyon başladıktan sonra yazın
- Büyük harf kullanın (BUY, SELL, CANCEL)
- Parametreleri doğru sırada yazın

### PCAP Dosyası Boş
- Simülasyonun tamamlanmasını bekleyin
- Log dizininde market_data.pcap dosyasını kontrol edin
- Wireshark ile açmayı deneyin

## Geliştirici Notları

### Yeni Sınıflar
- `OUCHMessageLogger`: OUCH mesajları için loglama
- `LiveOrderManager`: Canlı emir yönetimi
- `PCAPExporter`: Gelişmiş PCAP export (TCP + UDP)

### Kernel Değişiklikleri
- Live order input thread desteği
- Real-time command processing
- Enhanced message interception

Bu güncelleme ABIDES'i gerçek zamanlı trading simülasyonu için daha uygun hale getirir.

