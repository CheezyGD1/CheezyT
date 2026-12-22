FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=443
WORKDIR /app
COPY gateway ./gateway
EXPOSE 443
CMD ["python", "-m", "gateway.proxy"]
