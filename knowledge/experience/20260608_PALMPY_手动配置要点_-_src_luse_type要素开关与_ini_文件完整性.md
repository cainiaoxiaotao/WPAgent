# PALMPY 手动配置要点 - src_luse_type、要素开关与 ini 文件完整性

**记录时间**: 2026-06-08 23:55:42
**标签**: palmpy, configuration, troubleshooting, src_luse_type, dotlmbb, dolad, dopavedbb, change_npars, field_mapping

## PALMPY 手动配置运行经验

### 问题场景
使用 generate_palmpy_config 生成 palmpy.ini 后，远程执行 PALMPY 遇到多个配置错误。

### 关键问题与解决方案

1. **src_luse_type 字段名不匹配**
   - 症状：土地利用数据无法正确读取
   - 原因：generate_palmpy_config 默认 src_luse_type=OBJEKTART（瑞士数据标准），但 ESRI Sentinel-2 土地利用 shapefile 的字段是 lucode
   - 解决：手动修改 ini 中 src_luse_type = lucode

2. **要素开关与数据不匹配**
   - dotlmbb=True 但无 TLM 建筑块数据 → 改为 False
   - dolad=True 但无植被冠层数据 → 改为 False（否则报 zero-size array 错误）
   - dopavedbb=True 但无铺砌面数据 → 改为 False（否则报 NameError: paved 未定义）

3. **ini 文件节缺失**
   - 症状：configparser.NoSectionError: No section: 'change_npars'
   - 原因：手动创建的 ini 文件缺少 [change_npars] 和 [probes] 节
   - 解决：必须包含完整的 [change_npars]、[probes] 节（即使内容为空）

4. **建筑数据字段缺失**
   - OSM 建筑数据缺少 HEIGHT_TOP、ID、BLDGTYP 字段
   - Warning 但不影响 2D 建筑生成

### 最小可行配置（成都 1km 域）
```ini
[settings]
src_luse_type = lucode
...
[domain_0]
doterrain = True
dolandcover = True
dotlmbb = False
dopavedbb = False
dolad = False
dobuildings_2d = True
dobuildings_3d = False
...
```

### 执行方式
由于 generate_palmpy_config 不支持所有 ini 参数覆盖，需在远程手动创建完整的 palmpy.ini 文件，然后直接执行：
```bash
cd /home/zuofengtao/codex-managed/palmpy
python3 "static generator/make_static.py" /path/to/palmpy.ini
```