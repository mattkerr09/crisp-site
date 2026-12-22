# A certificate for crispvideo.app that only this throwaway runner trusts.
set -eu
D="$1"; mkdir -p "$D"; cd "$D"; export MSYS_NO_PATHCONV=1
openssl req -x509 -newkey rsa:2048 -nodes -days 5 -subj "/CN=Crisp runner test CA" -keyout ca.key -out ca.pem -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"
openssl req -new -newkey rsa:2048 -nodes -subj "/CN=crispvideo.app" -keyout key.pem -out leaf.csr
printf 'subjectAltName=DNS:crispvideo.app\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature\nbasicConstraints=CA:FALSE\n' > ext
openssl x509 -req -in leaf.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 5 -extfile ext -out leaf.pem
cat leaf.pem ca.pem > cert.pem
