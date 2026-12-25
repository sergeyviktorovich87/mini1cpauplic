import os,ipaddress
bind="0.0.0.0:8000"
workers=1
threads=2
timeout=45
graceful_timeout=15
keepalive=5
limit_request_line=4094
limit_request_fields=50
limit_request_field_size=8190
forwarded_allow_ips=str(ipaddress.ip_address(os.environ["MINI_PROXY_IP"]))
secure_scheme_headers={"X-FORWARDED-PROTO":"https"}
# Private URI query strings and credentials are not logged.
accesslog=None
errorlog="-"
worker_tmp_dir="/tmp"
max_requests=1000
max_requests_jitter=100

# Optional Gunicorn control server is disabled; container root and home stay read-only.
control_socket_disable=True
