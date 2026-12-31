"""画面に出す台詞と、読み上げる台詞をそろえるための共通の決まり。"""


def chosen(sentences, per_step):
    """3文で書いた以前の作品は、1文目と最後の文だけを使う。"""
    return [sentences[0], sentences[-1]] if len(sentences) > per_step else sentences


def bare(sentence):
    return sentence.removeprefix("「").removesuffix("」")
