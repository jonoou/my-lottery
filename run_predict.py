# -*- coding:utf-8 -*-
"""
Author: BigCat (Modified for Web JSON Export)
"""
import argparse
import json
import os
import time
import datetime
import numpy as np
import tensorflow as tf
from config import *
from get_data import get_current_number, spider
from loguru import logger

parser = argparse.ArgumentParser()
parser.add_argument('--name', default="ssq", type=str, help="选择训练数据: 双色球/大乐透")
args = parser.parse_args()

tf.compat.v1.disable_eager_execution()


def load_model(name):
    red_graph = tf.compat.v1.Graph()
    with red_graph.as_default():
        red_saver = tf.compat.v1.train.import_meta_graph(
            "{}red_ball_model.ckpt.meta".format(model_args[args.name]["path"]["red"])
        )
    red_sess = tf.compat.v1.Session(graph=red_graph)
    red_saver.restore(red_sess, "{}red_ball_model.ckpt".format(model_args[args.name]["path"]["red"]))
    logger.info("已加载红球模型！")

    blue_graph = tf.compat.v1.Graph()
    with blue_graph.as_default():
        blue_saver = tf.compat.v1.train.import_meta_graph(
            "{}blue_ball_model.ckpt.meta".format(model_args[args.name]["path"]["blue"])
        )
    blue_sess = tf.compat.v1.Session(graph=blue_graph)
    blue_saver.restore(blue_sess, "{}blue_ball_model.ckpt".format(model_args[args.name]["path"]["blue"]))
    logger.info("已加载蓝球模型！")

    with open("{}/{}/{}".format(model_path, args.name, pred_key_name)) as f:
        pred_key_d = json.load(f)

    current_number = get_current_number(args.name)
    logger.info("【{}】最近一期:{}".format(name_path[args.name]["name"], current_number))
    return red_graph, red_sess, blue_graph, blue_sess, pred_key_d, current_number


def get_red_ball_predict_result(red_graph, red_sess, pred_key_d, predict_features, sequence_len, windows_size):
    name_list = [(ball_name[0], i + 1) for i in range(sequence_len)]
    data = predict_features[["{}_{}".format(name[0], i) for name, i in name_list]].values.astype(int) - 1
    with red_graph.as_default():
        reverse_sequence = tf.compat.v1.get_default_graph().get_tensor_by_name(pred_key_d[ball_name[0][0]])
        pred = red_sess.run(reverse_sequence, feed_dict={
            "inputs:0": data.reshape(1, windows_size, sequence_len),
            "sequence_length:0": np.array([sequence_len] * 1)
        })
    return pred, name_list


def get_blue_ball_predict_result(blue_graph, blue_sess, pred_key_d, name, predict_features, sequence_len, windows_size):
    if name == "ssq":
        data = predict_features[[ball_name[1][0]]].values.astype(int) - 1
        with blue_graph.as_default():
            softmax = tf.compat.v1.get_default_graph().get_tensor_by_name(pred_key_d[ball_name[1][0]])
            pred = blue_sess.run(softmax, feed_dict={
                "inputs:0": data.reshape(1, windows_size)
            })
        return pred
    else:
        name_list = [(ball_name[1], i + 1) for i in range(sequence_len)]
        data = predict_features[["{}_{}".format(name[0], i) for name, i in name_list]].values.astype(int) - 1
        with blue_graph.as_default():
            reverse_sequence = tf.compat.v1.get_default_graph().get_tensor_by_name(pred_key_d[ball_name[1][0]])
            pred = blue_sess.run(reverse_sequence, feed_dict={
                "inputs:0": data.reshape(1, windows_size, sequence_len),
                "sequence_length:0": np.array([sequence_len] * 1)
            })
        return pred, name_list


def get_final_result(red_graph, red_sess, blue_graph, blue_sess, pred_key_d, name, predict_features, mode=0):
    m_args = model_args[name]["model_args"]
    if name == "ssq":
        # 修复原版 m_args["sequence_len"] 键名错误
        red_pred, red_name_list = get_red_ball_predict_result(
            red_graph, red_sess, pred_key_d,
            predict_features, m_args["red_sequence_len"], m_args["windows_size"]
        )
        blue_pred = get_blue_ball_predict_result(
            blue_graph, blue_sess, pred_key_d,
            name, predict_features, 0, m_args["windows_size"]
        )
        ball_name_list = ["{}_{}".format(name[mode], i) for name, i in red_name_list] + [ball_name[1][mode]]
        pred_result_list = red_pred[0].tolist() + blue_pred.tolist()
        return {
            b_name: int(res) + 1 for b_name, res in zip(ball_name_list, pred_result_list)
        }
    else:
        red_pred, red_name_list = get_red_ball_predict_result(
            red_graph, red_sess, pred_key_d,
            predict_features, m_args["red_sequence_len"], m_args["windows_size"]
        )
        blue_pred, blue_name_list = get_blue_ball_predict_result(
            blue_graph, blue_sess, pred_key_d,
            name, predict_features, m_args["blue_sequence_len"], m_args["windows_size"]
        )
        ball_name_list = ["{}_{}".format(name[mode], i) for name, i in red_name_list] + ["{}_{}".format(name[mode], i) for name, i in blue_name_list]
        pred_result_list = red_pred[0].tolist() + blue_pred[0].tolist()
        return {
            b_name: int(res) + 1 for b_name, res in zip(ball_name_list, pred_result_list)
        }


def save_web_json(name, next_issue, result_dict):
    """ 将历史开奖库与最新AI预测结果合并输出为前端专用 ssq_web_data.json """
    if name != "ssq":
        return
    save_dir = name_path[name]["path"]
    history_json_path = os.path.join(save_dir, "ssq_history.json")
    web_json_path = os.path.join(save_dir, "ssq_web_data.json")

    history_list = []
    if os.path.exists(history_json_path):
        with open(history_json_path, "r", encoding="utf-8") as f:
            history_list = json.load(f)

    red_balls = sorted([str(result_dict[f"红球_{i+1}"]).zfill(2) for i in range(6)])
    blue_ball = str(result_dict["蓝球"]).zfill(2)

    # 转换为北京时间 (UTC+8)
    bj_time = (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")

    web_payload = {
        "update_time": bj_time,
        "next_issue": str(next_issue),
        "ai_prediction": {
            "red": red_balls,
            "blue": blue_ball
        },
        "history": history_list
    }

    with open(web_json_path, "w", encoding="utf-8") as f:
        json.dump(web_payload, f, ensure_ascii=False, indent=2)
    logger.info(f"已成功生成前端聚合数据文件: {web_json_path}")


def run(name):
    try:
        red_graph, red_sess, blue_graph, blue_sess, pred_key_d, current_number = load_model(name)
        windows_size = model_args[name]["model_args"]["windows_size"]
        data = spider(name, 1, current_number, "predict")
        next_issue = int(current_number) + 1
        logger.info("【{}】预测期号：{}".format(name_path[name]["name"], next_issue))
        result = get_final_result(
            red_graph, red_sess, blue_graph, blue_sess, pred_key_d, name, data.iloc[:windows_size]
        )
        logger.info("预测结果：{}".format(result))
        save_web_json(name, next_issue, result)
    except Exception as e:
        logger.error("模型加载或预测失败，错误：{}".format(e))


if __name__ == '__main__':
    if not args.name:
        raise Exception("玩法名称不能为空！")
    else:
        run(args.name)
