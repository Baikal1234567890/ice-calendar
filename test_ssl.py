import smtplib
import ssl
import socket
import traceback

host = "smtp.gmail.com"

print("Резолв:", socket.getaddrinfo(host, 465, proto=socket.IPPROTO_TCP))

print("\n=== SMTP_SSL 465 ===")
try:
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(host, 465, timeout=20, context=ctx) as s:
        print("Соединение и greeting OK")
        s.login("sport.school.eks@gmail.com", "ejgwlxbsorhspygc")
        print("OK: SSL + логин прошли")
except Exception as e:
    print("FAIL:", type(e).__name__, e)
    traceback.print_exc()
