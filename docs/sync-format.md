# 同步包格式 v1

PC 与安卓使用完全相同的 zip 结构。文件名为“邮戳集邮册_同步_时间.zip”，建议勾选压缩图片。

## 包结构

    manifest.json
    data/offices.jsonl
    data/postmarks.jsonl
    data/images.jsonl
    images/<image_uid>.<ext>

## manifest.json

    {
      "format": "stamp-album-sync",
      "version": 1,
      "app": "StampAlbum",
      "app_version": "2.0.0",
      "exported_at": "2026-12-04T05:07:18.990Z",
      "device_id": "……",
      "device_name": "JiTong_Y7000X",
      "image_mode": "original 或 compressed",
      "counts": {
        "offices": 1911,
        "postmarks": 276,
        "images": 185,
        "image_files": 185
      }
    }

- version 高于程序支持版本时拒绝导入。
- counts 只用于预览展示；实际以 JSONL 内容为准。
- image_mode 为 compressed 时，图片可能已被缩放/重编码为 JPEG，原图不受影响。

## 行格式

每个 JSONL 文件每行一个 JSON 对象，UTF-8，无 BOM。

offices.jsonl：

    {
      "uid": "32位十六进制",
      "province": "江西省", "city": "南昌市", "county": "东湖区",
      "sitename": "公园邮政所", "zipcode": "330008", "jinrong": "是",
      "address": "……", "phone": "……", "time": "周一营业；……",
      "site_suffix": "", "update_time": "2026-06-07",
      "updated_at": "2026-06-07T00:00:00.000Z",
      "deleted_at": null
    }

postmarks.jsonl：

    {
      "uid": "……", "office_uid": "……",
      "status_ri": 1, "note": "2024年11月23日集",
      "status_jing": 1, "jing_information": "……",
      "update_time": "2026-06-06",
      "updated_at": "2026-06-06T00:00:00.000Z",
      "deleted_at": null
    }

images.jsonl：

    {
      "uid": "……", "office_uid": "……",
      "sha256": "……", "size": 123456, "ext": "jpg",
      "updated_at": "2026-06-07T00:00:00.000Z",
      "deleted_at": null,
      "file": "images/<uid>.jpg"
    }

删除标记（墓碑）也会导出：deleted_at 非空、file 为 null、不包含图片文件。

## 合并规则

1. 以 UID 为主键匹配本地记录；旧数据没有 UID 时，先按“省+市+县+网点名称”找本地记录并继承其 UID，找不到则新建 UID。
2. UpdatedAt 使用 UTC ISO 时间，字符串可直接比较：
   - 导入方更新：覆盖字段（包括 DeletedAt）。
   - 导入方更旧或相等：跳过；相等但字段不同计入 conflicts，供人工核对。
3. 跑戳记录优先按 UID 匹配，其次按 office_uid 对应的本地网点匹配。
4. 图片按 UID 匹配；新图片的文件内容按 SHA-256 记录。删除图片时清空 img 并写 DeletedAt。
5. 删除网点会同时写网点、其跑戳记录、其图片的 DeletedAt，并清空图片 blob；导入后所有查询按 DeletedAt 过滤。
6. 整个合并过程在单个事务内；任一步失败回滚。PC 在事务前用 SQLite backup 生成备份；安卓用 VACUUM INTO 生成备份。

## 隐私

同步包含完整网点、跑戳和戳图，属于私有数据。仓库不包含数据库、备份或同步包；不要把这些文件提交到 GitHub/Gitee。