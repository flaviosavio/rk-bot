import http.client
import urllib.request
import socks


from datetime import datetime
#from pytz import timezone



def log():
    fmt = "%a %b %d %H:%M:%S %Y %Z"
    now_time = datetime.now()#timezone('Asia/Kolkata'))
    return now_time.strftime(fmt) + ": "



class SocksiPyConnection(http.client.HTTPConnection):
    def __init__(self, proxytype, proxyaddr, proxyport = None, rdns = True, username = None, password = None, *args, **kwargs):
        self.proxyargs = (proxytype, proxyaddr, proxyport, rdns, username, password)
        http.client.HTTPConnection.__init__(self, *args, **kwargs)

    def connect(self):
        self.sock = socks.socksocket()
        self.sock.setproxy(*self.proxyargs)
        if isinstance(self.timeout, float):
            self.sock.settimeout(self.timeout)
        self.sock.connect((self.host, self.port))


class SocksiPyHandler(urllib.request.HTTPHandler):
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kw = kwargs
        urllib.request.HTTPHandler.__init__(self)

    def http_open(self, req):
        def build(host, port=None, timeout=0):
            conn = SocksiPyConnection(*self.args, host=host, port=port, timeout=timeout, **self.kw)
            return conn
        return self.do_open(build, req)
