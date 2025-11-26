#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time : 2025/8/21 12:04
# @Author : 桐
# @QQ:1041264242
# 注意事项：
"""
该文件用于调用PDF转换为Markdown格式的方法
"""

from app.core.config import MinerU_Token, OUTPUT_PATH
import re
import time
import zipfile
import pandas as pd
import requests
import os


def download_zip_file(url, zip_save_path):
    """
    下载ZIP文件并保存至指定路径

    Args:
        url: ZIP下载链接
        zip_save_path: 保存路径

    Returns:
        None
    """
    response = requests.get(url, timeout=600)
    if response.status_code == 200:
        with open(zip_save_path, 'wb') as file:
            file.write(response.content)
        print(f"ZIP 文件已下载到: {zip_save_path}")
    else:
        print(f"无法下载 ZIP 文件，状态码: {response.status_code}")


def find_md_files_in_zip(zip_path, copy_path, batch_id):
    """
    解压ZIP中所有Markdown文件并避免覆盖，重命名为 batch_id_序号.md

    Args:
        zip_path: ZIP文件路径
        copy_path: 提取目标目录
        batch_id: 批次ID前缀

    Returns:
        list: 提取的md文件列表
    """
    md_files = []
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        for file in zip_ref.namelist():
            if file.endswith('.md'):
                md_files.append(file)
        if md_files:
            print("在 ZIP 文件中找到的 MD 文件")
            for idx, md_file in enumerate(md_files, start=1):
                extracted_path = zip_ref.extract(md_file, copy_path)
                new_file_path = os.path.join(copy_path, f"{batch_id.rstrip('.md')}_{idx}.md")
                os.replace(extracted_path, new_file_path)
                print(f"已提取并重命名为: {new_file_path}")
        else:
            print("ZIP 文件中没有找到 MD 文件")
    return md_files


def extract_pdf_name(path):
    """
    从路径中提取PDF文件名（不含扩展名）

    Args:
        path: 文件路径

    Returns:
        str: 提取出的文件名
    """
    match = re.search(r"([^\\]+)\.pdf$", path, re.IGNORECASE)
    if match:
        pdf_name = match.group(1)
        print("提取的 PDF 文件名称:", pdf_name)
        return pdf_name
    print("未找到 PDF 文件名称")
    return None


def download_file_mineruapi(batch_id, topic, user_id, task, max_wait_seconds=3600, poll_interval_seconds=5):
    """
    轮询 MinerU 批次结果，增加总等待上限与轮询间隔

    Args:
        batch_id: 批次ID
        topic: 主题名
        user_id: 用户ID
        task: Celery任务对象
        max_wait_seconds: 最大等待时间（秒）
        poll_interval_seconds: 轮询间隔（秒）

    Returns:
        bool: True 表示已成功下载并提取，False 表示失败或超时
    """
    task_id = getattr(task, 'request', {}).get('id', 'default_task_id') if task else 'default_task_id'
    file_path_prefix = fr"{OUTPUT_PATH}/{user_id}/{task_id}/{topic}/Paper"
    start_ts = time.time()
    token = MinerU_Token
    header = {'Content-Type': 'application/json', 'Authorization': f'Bearer {token}'}

    while True:
        if time.time() - start_ts > max_wait_seconds:
            print(f"Timeout: MinerU batch {batch_id} exceeded {max_wait_seconds}s")
            return False

        url = f'https://mineru.net/api/v4/extract-results/batch/{batch_id}'
        res = requests.get(url, headers=header, timeout=600)
        data = res.json()
        state = data["data"]["extract_result"][0]["state"]

        if state == "done":
            directory = fr"{file_path_prefix}/markdown"
            zip_dir = fr"{file_path_prefix}/zip"
            os.makedirs(directory, exist_ok=True)
            os.makedirs(zip_dir, exist_ok=True)

            download_zip_file(url=data["data"]["extract_result"][0]["full_zip_url"],
                              zip_save_path=zip_dir + fr"/{batch_id}.zip")
            find_md_files_in_zip(zip_path=zip_dir + f"/{batch_id}.zip", copy_path=directory, batch_id=f"{batch_id}.md")
            return True
        elif state in ("waiting-file", "running"):
            time.sleep(poll_interval_seconds)
            continue
        else:
            print(f"Error downloading file: state={state}, batch_id={batch_id}")
            return False


def pdf2md_mineruapi(file_path, topic, user_id, task):
    """
    将本地PDF上传至 MinerU 并下载转换后的 Markdown，带超时与轮询

    Args:
        file_path: 本地PDF路径
        topic: 主题名
        user_id: 用户ID
        task: Celery任务对象

    Returns:
        str|int: 成功返回 batch_id，失败返回 0
    """
    task_id = getattr(task, 'request', {}).get('id', 'default_task_id') if task else 'default_task_id'
    down_history = fr"{OUTPUT_PATH}/{user_id}/{task_id}/{topic}/down_history.xlsx"
    os.makedirs(os.path.dirname(down_history), exist_ok=True)
    if not os.path.exists(down_history):
        pd.DataFrame().to_excel(down_history, index=False)
    df = pd.read_excel(down_history)
    pdf_name = extract_pdf_name(path=file_path)
    for index, row in df.iterrows():
        if row['Paper'] == pdf_name:
            download_file_mineruapi(batch_id=row['Batch_ID'], topic=topic, user_id=user_id, task=task)
            return row['Batch_ID']

    url = 'https://mineru.net/api/v4/file-urls/batch'
    token = MinerU_Token
    header = {'Content-Type': 'application/json', 'Authorization': f"Bearer {token}"}
    data = {
        "enable_formula": True,
        "language": "en",
        "layout_model": "doclayout_yolo",
        "enable_table": True,
        "files": [{"name": file_path, "is_ocr": True, "data_id": "abcd"}]
    }
    try:
        response = requests.post(url, headers=header, json=data, timeout=600)
        if response.status_code == 200:
            result = response.json()
            if result["code"] == 0:
                batch_id = result["data"]["batch_id"]
                urls = result["data"]["file_urls"]
                with open(file_path, 'rb') as f:
                    res_upload = requests.put(urls[0], data=f, timeout=600)
                if res_upload.status_code == 200:
                    print("upload success")
                else:
                    print("upload failed")
                download_file_mineruapi(batch_id=batch_id, topic=topic, user_id=user_id, task=task)
                new_row = {'Paper': pdf_name, 'Batch_ID': batch_id}
                df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
                df.to_excel(down_history, index=False)
                return batch_id
            else:
                print('apply upload url failed,reason:{}'.format(result.get('msg', 'unknown')))
        else:
            print('response not success. status:{} ,result:{}'.format(response.status_code, response))
    except Exception as err:
        print(err)

    return 0

# print(pdf2md_mineruapi(file_path="..\\Temp\\pulsar candidate classification\\Paper\\pdf\\AnomalyR1_ A GRPO-based End-to-end MLLM for Industrial Anomaly Detection.pdf",topic="pulsar candidate classification"))
