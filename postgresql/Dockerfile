# PostgreSQL with Korean locale support
FROM pgvector/pgvector:pg15

# Install locale packages
RUN apt-get update && apt-get install -y \
    locales \
    && rm -rf /var/lib/apt/lists/*

# Generate Korean locale
RUN sed -i '/ko_KR.UTF-8/s/^# //g' /etc/locale.gen && \
    locale-gen

# Set environment variables
ENV LANG=ko_KR.UTF-8
ENV LANGUAGE=KO_KR:ko
ENV LC_ALL=ko_KR.UTF-8
