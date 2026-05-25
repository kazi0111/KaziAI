@echo off 
set PYTHONIOENCODING=utf-8 
cd /d C:\KaziAI\windows 
python kazi_server.py >> C:\KaziAI\kazi_server.log 2>&1 
