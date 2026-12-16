# -*- coding:utf-8 -*-
"""
Author: BigCat (Modified for Frontend JSON/TXT Export)
"""
import argparse
import json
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
    'accept': '*/*',
    'accept-encoding': 'gzip, deflate, br, zstd',
    'accept-language': 'zh-CN,zh;q=0.9',
    'priority': 'u=1, i',
    'sec-ch-ua': '"Chromium";v="128", "Not;A=Brand";v="24", "Google Chrome";v="128"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'Referer': 'https://500.com',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'user-agent': 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0.0.0 Mobile Safari/537.36'
}


def get_url(name):
    url = "https://datachart.500.com/{}/history/".format(name)
    path = "newinc" if name in ["ssq", "dlt", "qlc"] else "inc"
    path += "/history.php?start={}&end="
    return url, path


def get_current_number(name):
    url, path = get_url(name)
    url = "{}{}".format(url, "history.shtml")
    r = requests.get(url=url, impersonate="chrome116", headers=headers, timeout=15)
    r.encoding = "gb2312"
    soup = BeautifulSoup(r.text, "lxml")
    current_num = soup.find("div", class_="wrap_datachart").find("input", id="end")["value"]
    return current_num


def export_frontend_files(data, save_dir):
    """ 为前端选号系统生成纯净的 JSON 和 TXT 文件（无多余索引列，补齐两位数字） """
    clean_records = []
    txt_lines = []

    for row in data:
        issue = str(row.get("期数", "")).strip()
        reds = [str(row.get(f"红球_{i+1}", "")).strip().zfill(2) for i in range(6)]
        blue = str(row.get("蓝球", "")).strip().zfill(2)

        if not issue:
            continue

        # 1. 结构化 JSON 格式（方便前端 fetch 直接解析渲染历史碰撞库与走势）
        clean_records.append({
            "issue": issue,
            "red": reds,
            "blue": blue
        })

        # 2. 纯文本格式：期号 红1 红2 红3 红4 红5 红6 + 蓝球（方便批量粘贴导入）
        txt_lines.append(f"{issue} {' '.join(reds)} + {blue}")

    # 写入 ssq_history.json
    json_path = os.path.join(save_dir, "ssq_history.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(clean_records, f, ensure_ascii=False, indent=2)

    # 写入 ssq_history.txt
    txt_path = os.path.join(save_dir, "ssq_history.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(txt_lines) + "\n")

    logger.info(f"已同步生成前端专用文件: {json_path} 与 {txt_path}")


def spider(name, start, end, mode):
    url, path = get_url(name)
    url = "{}{}{}".format(url, path.format(start), end)
    r = requests.get(url=url, impersonate="chrome116", headers=headers, timeout=15)
    r.encoding = "gb2312"
    soup = BeautifulSoup(r.text, "lxml")
    trs = soup.find("tbody", attrs={"id": "tdata"})
    if trs:
        trs = trs.find_all("tr")
    else:
        trs = soup.find('div', class_='chart').find_all("tr")
    data = []
    for tr in trs:
        item = dict()
        tds = tr.find_all("td")
        if len(tds) < 8 and name in ["ssq", "dlt"]:
            continue

        if name == "ssq":
            item[u"期数"] = tds[0].get_text().strip()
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
        else:
            logger.warning("抱歉，没有找到数据源！")

        data.append(item)

    if name == 'qlc' or name == 'qxc':
        data = data[1:]

    if mode == "train":
        df = pd.DataFrame(data)
        # 保留原 data.csv 供模型训练使用
        df.to_csv("{}{}".format(name_path[name]["path"], data_file_name), encoding="utf-8")
        # 双色球额外导出无索引列的 JSON 和 TXT 文件供前端调用
        if name == "ssq":
            export_frontend_files(data, name_path[name]["path"])
        return df
    elif mode == "predict":
        return pd.DataFrame(data)


def run(name):
    current_number = get_current_number(name)
    logger.info("【{}】最新一期期号：{}".format(name_path[name]["name"], current_number))
    logger.info("正在获取【{}】数据。。。".format(name_path[name]["name"]))
    if not os.path.exists(name_path[name]["path"]):
        os.makedirs(name_path[name]["path"])
    data = spider(name, 1, current_number, "train")
    if "data" in os.listdir(os.getcwd()):
        logger.info("【{}】数据准备就绪，共{}期...".format(name_path[name]["name"], len(data)))
    else:
        logger.error("数据文件不存在！")


if __name__ == "__main__":
    if not args.name:
        raise Exception("玩法名称不能为空！")
    else:
        run(name=args.name)
