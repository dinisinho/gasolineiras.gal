# Alpine usa musl, que crea fíos coa chamada clone e non con clone3.
# Así a imaxe funciona tamén con versións antigas de podman/docker, onde
# o perfil seccomp bloquea clone3 e Python falla con "can't start new thread".
FROM python:3.13-alpine

ENV TZ="Europe/Madrid" \
    PIP_PROGRESS_BAR=off \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONUNBUFFERED=1

RUN apk add --no-cache tzdata

WORKDIR /usr/src/app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD [ "python", "gasolineiras/gasolineiras.py" ]
