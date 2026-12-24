@echo off
cd /d "%~dp0"
echo Scarico di nuovo la wiki dei Regni: servono alcuni minuti.
py -3 raccogli.py
pause
