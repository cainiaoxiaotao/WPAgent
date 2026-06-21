# 临时修正namelist.input中的vert_refine_method格式

**记录时间**: 2026-06-07 10:38:19
**标签**: wrf, namelist, bug

generate_namelist工具生成的namelist.input中，vert_refine_method会输出Python列表格式[0,0,0,0]，需要手动修正为Fortran格式0,0,0,0。