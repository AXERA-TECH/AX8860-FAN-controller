
@echo off
color 17

set input=
set /p input=请输入新工程名称:

rem 输出得到的输入信息

echo 新工程名称：%input%

cd ../
ren *.uvprojx  %input%.uvprojx
ren *.uvoptx  %input%.uvoptx
del /q *.uvgui* 
echo 新工程重命名完成！

del /s /f /q .\Output\Listings\*.*
del /s /f /q .\Output\Objects\*.*
echo 旧文件清空完成！

