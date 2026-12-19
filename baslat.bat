@echo off
title Pan-Tilt Lazer Taret - Kontrol Merkezi
cd /d "%~dp0"
python "software\kontrol_paneli.py"
if errorlevel 1 pause
