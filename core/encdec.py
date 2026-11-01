# -*- coding: utf-8 -*-
"""银行函证加密包解密（纯 Python 国密实现）。

加密包格式（银行函证区块链平台官方加解密工具产物）：
  一个 .zip 包，内含：
    - scode.txt        文件密钥的 SM2 密文（hex 文本）
    - <原文件名>       文件本体，用 SM4-ECB（无填充）加密

解密流程：
  1. 解 zip，读取 scode.txt
  2. SM2 解密 scode（C1C2C3 顺序、不带 Z 值、私钥来自 privateKey.pri）
     得到 32 字节文件密钥 —— 内容是一个 16 字节 SM4 密钥的 ASCII hex 字符串
  3. 将 32 字节 hex 字符串转成 16 字节真实 SM4 密钥
  4. 用 SM4-ECB（无填充）解密文件本体

依赖 core.sm_crypto（自研纯 Python SM2/SM3/SM4，已用标准测试向量与
真实样例端到端验证）。
"""
import zipfile
from pathlib import Path

from core import config
from core.sm_crypto import sm2_decrypt, sm4_crypt

# SM2 密文布局：C1C2C3（新国标推荐 C1C3C2，但官方工具实测用 C1C2C3），不带 Z 值
_SM2_MODE = 0
_USE_Z = False


def _load_private_key() -> str:
    """从 privateKey.pri 读取私钥（去掉可能的 00 前导与空白）。"""
    if not config.ENCDEC_PRIKEY.exists():
        raise FileNotFoundError(
            f"未找到解密私钥 privateKey.pri，请将其放到程序目录：{config.ENCDEC_PRIKEY.parent}")
    raw = config.ENCDEC_PRIKEY.read_text(encoding="utf-8").strip()
    raw = raw.lstrip("\ufeff").strip()
    # 去掉前导 00（BouncyCastle BigInteger 正数符号前缀）
    raw = raw.lower()
    if len(raw) > 64 and raw.startswith("00"):
        raw = raw[2:]
    if len(raw) != 64 or any(c not in "0123456789abcdef" for c in raw):
        raise ValueError(f"privateKey.pri 内容非法（应为 64 位十六进制私钥）: {raw[:16]}...")
    return raw


def decrypt_package(zip_path, out_dir=None) -> dict:
    """解密一个加密包（zip）。

    返回 {zip_name, ok, out_dir, files:[...], error}。
    解出的文件写入 out_dir（默认 config.ENCDEC_DECRYPT_DIR / zip 名）。
    """
    zip_path = Path(zip_path)
    result = {"zip": zip_path.name, "ok": False, "out_dir": None,
              "files": [], "error": None}
    try:
        private_key = _load_private_key()
    except Exception as e:
        result["error"] = f"读取私钥失败：{e}"
        return result

    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            # 找 scode 文件
            scode_name = next((n for n in names if "scode" in n.lower()), None)
            if scode_name is None:
                result["error"] = "加密包内缺少 scode 文件"
                return result
            scode_hex = zf.read(scode_name).decode("utf-8").strip()
            scode = bytes.fromhex(scode_hex)

            # SM2 解出文件密钥
            key_material = sm2_decrypt(scode, private_key, mode=_SM2_MODE, use_z=_USE_Z)
            if key_material is None:
                result["error"] = "SM2 解密文件密钥失败（C3 校验不通过，私钥可能不匹配）"
                return result
            # 32 字节 ASCII hex → 16 字节真实密钥
            key_text = key_material.decode("ascii")
            if len(key_text) != 32:
                result["error"] = f"文件密钥长度异常（{len(key_text)}），无法解析"
                return result
            sm4_key = bytes.fromhex(key_text)

            # 解出所有非 scode 文件
            out_dir = Path(out_dir) if out_dir else config.ENCDEC_DECRYPT_DIR / zip_path.stem
            out_dir.mkdir(parents=True, exist_ok=True)
            for name in names:
                if name == scode_name or name.endswith("/"):
                    continue
                data = zf.read(name)
                plain = sm4_crypt(sm4_key, data, decrypt=True)
                target = out_dir / ("解密_" + Path(name).name)
                target.write_bytes(plain)
                result["files"].append(target.name)
        result["ok"] = True
        result["out_dir"] = str(out_dir)
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    return result


def decrypt_many(zip_paths, out_root=None, progress=None, log=None) -> list:
    """批量解密多个加密包。

    zip_paths: 加密包路径列表
    out_root: 输出根目录（None 用 config.ENCDEC_DECRYPT_DIR）
    progress: 可选回调 (done, total, msg)
    log: 可选回调 (msg)
    返回结果列表（同 decrypt_package 单条结构）。
    """
    results = []
    total = len(zip_paths)
    for i, zp in enumerate(zip_paths, 1):
        if log:
            log(f"解密 ({i}/{total})：{Path(zp).name}")
        r = decrypt_package(zp, out_dir=None if out_root is None else Path(out_root) / Path(zp).stem)
        results.append(r)
        if progress:
            progress(i, total, f"{Path(zp).name}：{'成功' if r['ok'] else '失败（' + str(r['error']) + '）'}")
    return results
