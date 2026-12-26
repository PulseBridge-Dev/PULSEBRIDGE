FROM mongo:8.0
RUN apt-get update && apt-get install -y --no-install-recommends age && rm -rf /var/lib/apt/lists/* \
    && mkdir /archives && chown mongodb:mongodb /archives
COPY backup.sh /backup.sh
RUN sed -i 's/\r$//' /backup.sh
USER mongodb
ENTRYPOINT ["bash", "/backup.sh"]
