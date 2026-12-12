# G-1.1 genişletilmiş ön deney (fencing + quorum kararı + sonuç tekilleştirme)

17 Kasım 2026 ön deneyi (tek görev, tek deneme, dönem numarası) şu yönlerden genişletildi:
mesaj zarfı v1.0, quorum kararı ve beş alan eşleşmesi, monoton token, iki seviyeli fencing (sonuç kabulü + kaynak),
rutin görevde sonuç tekilleştirme, 6 senaryo × N tekrar.

```bash
python run_trials.py -n 30 --out results   # yerel mod (Docker gerekmez); çıkış kodu 0 = tüm senaryolar beklenen sonucu verdi
bash run_docker.sh                          # S2 senaryosu gerçek Docker ağ kopmasıyla (henüz doğrulanmadı)
```

Senaryolar: S1 rutin mükerrer yürütme → 1 kabul + 1 duplicate · S2 eski token ağ dönüşünde 409 (hem etki hem sonuç) ·
S3 yetersiz oy / oy veren olmayan oylar → reddedilir · S4 yanlış sahip ve bilinmeyen gelecek token → reddedilir ·
S5 monoton olmayan token → 409 · S6 desteklenmeyen olay türü (ör. kritik lease_renewed) → 422, mevcut yetki bozulmaz.

Sınırlar (rapora aynen yazılmalı): yerel modda ağ kopması dosya ile taklit edilir; lease süresi yazılımda zamanlayıcı
değil sabit bekleme; quorum kararı gerçek bir konsensüs protokolü değil, oy listesi doğrulamasıdır (G-2.2 kapsamı);
imza yok (G-5.x); tek sink süreci; ölçekten ve gerçek ağ koşullarından genelleme yapılamaz.
`ENVELOPE_SCHEMA` ortam değişkeni (run_trials.py varsayılan olarak ayarlar) tüm zarfları `schemas/message_envelope.schema.json`
ile doğrular. S6, zarf ve yetki/lease şemalarını doğrulamak için `requirements-dev.txt` içindeki `jsonschema` paketini gerektirir.
Doğrulama yapılamadığında S6 başarısız olur. Diğer senaryolarda şema doğrulaması isteğe bağlıdır.
