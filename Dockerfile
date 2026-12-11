FROM python:3.12

WORKDIR /work
RUN pip install --no-cache-dir flask==3.0.3

# The Adwa CTF platform injects the real flag via FLAG/ADWA_FLAG/
# CHALLENGE_FLAG and/or /flag, /flag.txt, /app/flag.txt.  Do not bake it in.
COPY app/main.py /work/main.py
EXPOSE 8099
CMD ["python", "main.py"]
