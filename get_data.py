# -*- coding:utf-8 -*-
"""
Author: BigCat (Enhanced Anti-Block & Fallback for GitHub Actions)
"""
import argparse
import json
import re
import pandas as pd
from bs4 import BeautifulSoup
from loguru import logger
from config import os, name_path, data_file_name
from curl_cffi import requests
from bs4 import XMLParsedAsHTMLWarning

import warnings
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

parser = argparse.ArgumentParser()
parser.add_argument('--name', default="ssq", type=str, help="选择爬取数据: 双色球/大乐透")
args = parser.parse_args()

headers = {
    'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8',
    'Referer': 'https://500.com',
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def get_url(name):
    host = ".".join(["datachart", "500", "com"])
    url = f"https://{host}/{name}/history/"
    path = "newinc" if name in ["ssq", "dlt", "qlc"] else "inc"
    path += "/history.php?start={}&end="
    return url, path

def fetch_from_cwl_fallback():
    """ 备用官方数据源：中国福彩网历史开奖 JSON 接口 """
    logger.warning("500彩票网返回异常，正在切换至中国福彩网官方备用接口...")
    domain = ".".join(["www", "cwl", "gov", "cn"])
    cwl_url = f"https://{domain}/cwl_admin/front/cwlkj/search/kjxx/findDrawNotice"
    cwl_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": f"https://{domain}/ygkj/wqkjgg/ssq/"
    }
    params = {
        "name": "ssq",
        "issueCount": "",
        "issueStart": "",
        "issueEnd": "",
        "dayStart": "",
        "dayEnd": "",
        "pageNo": "1",
        "pageSize": "3000",
        "week": "",
        "systemType": "PC"
    }
    r = requests.get(cwl_url, params=params, headers=cwl_headers, impersonate="chrome120", timeout=20)
    res_json = r.json()
    result_list = res_json.get("result", [])
    data = []
    for row in result_list:
        code = str(row.get("code", "")).strip()
        if len(code) == 7 and code.startswith("20"):
            code = code[2:]
        reds = str(row.get("red", "")).split(",")
        blue = str(row.get("blue", "")).strip()
        if len(reds) == 6 and blue:
            item = {u"期数": code}
            for i in range(6):
                item[u"红球_{}".format(i + 1)] = reds[i].strip().zfill(2)
            item[u"蓝球"] = blue.zfill(2)
            data.append(item)
    return data

def get_current_number(name):
    """ 直接从全量接口提取最新一期期号，绕过 history.shtml 静态页拦截 """
    if name == "ssq":
        df = spider("ssq", "03001", "99999", "predict")
        if not df.empty:
            return str(df.iloc[0]["期数"]).strip()
    url, path = get_url(name)
    url = "{}{}".format(url, "history.shtml")
    r = requests.get(url=url, impersonate="chrome120", headers=headers, timeout=15)
    r.encoding = "gb2312"
    soup = BeautifulSoup(r.text, "lxml")
    wrap = soup.find("div", class_="wrap_datachart")
    if wrap and wrap.find("input", id="end"):
        return wrap.find("input", id="end")["value"]
    return "99999"

def export_frontend_files(data, save_dir):
    """ 为前端选号系统生成纯净的 JSON 和 TXT 文件 """
    clean_records = []
    txt_lines = []

    for row in data:
        issue = str(row.get("期数", "")).strip()
        reds = [str(row.get(f"红球_{i+1}", "")).strip().zfill(2) for i in range(6)]
        blue = str(row.get("蓝球", "")).strip().zfill(2)

        if not issue:
            continue

        clean_records.append({
            "issue": issue,
            "red": reds,
            "blue": blue
        })
        txt_lines.append(f"{issue} {' '.join(reds)} + {blue}")

    json_path = os.path.join(save_dir, "ssq_history.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(clean_records, f, ensure_ascii=False, indent=2)

    txt_path = os.path.join(save_dir, "ssq_history.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(txt_lines) + "\n")

    logger.info(f"已同步生成前端专用文件: {json_path} 与 {txt_path}")

def spider(name, start, end, mode):
    url, path = get_url(name)
    full_url = "{}{}{}".format(url, path.format(start), end)
    data = []

    try:
        r = requests.get(url=full_url, impersonate="chrome120", headers=headers, timeout=15)
        r.encoding = "gbk"
        soup = BeautifulSoup(r.text, "lxml")
        trs = soup.find("tbody", attrs={"id": "tdata"})
        if trs:
            trs = trs.find_all("tr")
        elif soup.find('div', class_='chart'):
            trs = soup.find('div', class_='chart').find_all("tr")
        else:
            trs = []

        for tr in trs:
            item = dict()
            tds = tr.find_all("td")
            if len(tds) < 8 and name in ["ssq", "dlt"]:
                continue

            if name == "ssq":
                issue_txt = tds[0].get_text().strip()
                if not issue_txt.isdigit():
                    continue
                item[u"期数"] = issue_txt
                for i in range(6):
                    item[u"红球_{}".format(i+1)] = tds[i+1].get_text().strip()
                item[u"蓝球"] = tds[7].get_text().strip()

            elif name == "dlt":
                item[u"期数"] = tds[0].get_text().strip()
                for i in range(5):
                    item[u"红球_{}".format(i+1)] = tds[i+1].get_text().strip()
                for j in range(2):
                    item[u"蓝球_{}".format(j+1)] = tds[6+j].get_text().strip()

            elif name == "qlc":
                item[u"期数"] = tds[0].get_text().strip()
                number = (tds[1].get_text().strip()).split(" ")
                for i, num in enumerate(number):
                    if i < 7:
                        item[u"红球_{}".format(i + 1)] = num
                    else:
                        item[u"蓝球"] = num

            elif name == "qxc":
                item[u"期数"] = tds[0].get_text().strip()
                number = (tds[1].get_text().strip()).split(" ")
                for i, num in enumerate(number):
                    if i < 6:
                        item[u"红球_{}".format(i + 1)] = num
                    else:
                        item[u"蓝球"] = num
            data.append(item)
    except Exception as e:
        logger.warning(f"主数据源请求异常: {e}")

    # 如果 500 彩票网被境外 IP 拦截导致未抓到数据，自动启用福彩网官方备用接口
    if len(data) == 0 and name == "ssq":
        data = fetch_from_cwl_fallback()

    if len(data) == 0:
        raise RuntimeError("主数据源与备用数据源均未能获取到有效开奖数据，请检查网络风控！")

    if name == 'qlc' or name == 'qxc':
        data = data[1:]

    if mode == "train":
        df = pd.DataFrame(data)
        df.to_csv("{}{}".format(name_path[name]["path"], data_file_name), encoding="utf-8")
        if name == "ssq":
            export_frontend_files(data, name_path[name]["path"])
        return df
    elif mode == "predict":
        return pd.DataFrame(data)

def run(name):
    if not os.path.exists(name_path[name]["path"]):
        os.makedirs(name_path[name]["path"])
    logger.info("正在获取【{}】最新全量数据。。。".format(name_path[name]["name"]))
    data = spider(name, "03001", "99999", "train")
    current_number = str(data.iloc[0]["期数"]).strip()
    logger.info("【{}】最新一期期号：{}".format(name_path[name]["name"], current_number))
    if "data" in os.listdir(os.getcwd()):
        logger.info("【{}】数据准备就绪，共{}期...".format(name_path[name]["name"], len(data)))
    else:
        logger.error("数据文件不存在！")

if __name__ == "__main__":
    if not args.name:
        raise Exception("玩法名称不能为空！")
    else:
        run(name=args.name)
