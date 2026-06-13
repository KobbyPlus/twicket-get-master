import webbrowser
import time
import platform

print('Platform:', platform.system())
try:
    webbrowser.open('https://example.com', new=2)
    print('webbrowser.open called')
except Exception as e:
    print('webbrowser.open error', repr(e))

if platform.system() == 'Windows':
    try:
        import winsound
        winsound.Beep(2000, 300)
        time.sleep(0.1)
        winsound.Beep(2000, 300)
        print('winsound.Beep called')
    except Exception as e:
        print('winsound error', repr(e))
else:
    print('Non-Windows: bell')
    print('\a')
