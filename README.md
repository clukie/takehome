# takehome

不规则多边形储物间内的矩形物体摆放求解器。

## 1. 工具使用说明
1. 使用chatgpt
2. 首先使用其帮我理清思路,如何实现目标,并将题目整体拆分为四个部分,包括多边形轮廓建模、矩形物体建模、门禁区处理、冰箱开门边约束、碰撞检测和搜索策略的这几个子问题.然后根据所给的思路和我所自己的理解进行整合,并且辅助生成代码,然后进行测试.  
3.  首先检查了生成的核心代码发现gpt未能成功解决一些逻辑问题,包括"贴墙优先"不是绝对硬约束,而gpt实现核心代码的过程中由于贪心算法的缘故,将其优先值提的很高,导致前几次的测试中会有些用例不通过.并且区分好内外开门的问题,外开门的约束会比较松,因此可以在只要不贴近的情况下,可以进行部分占用.然后还有最后的测试环节,对所有生成的测试进行检查看是否有达到效果.
## 2. 核心代码实现逻辑说明

代码入口为 `takehome.py`。程序读取输入 JSON 后，将房间、门和物品统一转换成几何对象进行计算。

核心流程如下：

1. 使用 Shapely 的 `Polygon` 建立房间轮廓。
2. 根据门的两个端点建立门禁区：
   - 外开门：只保留门线附近的禁放缓冲区，避免物品遮挡门。
   - 内开门：额外生成门宽 `N x N` 的室内开门占用区域。
3. 将每个物品建模为可旋转矩形，输出结果中的 `center` 为矩形中心点，`rotation` 为相对输入尺寸初始方向的旋转角度。
4. 沿房间每条墙边生成候选位置：
   - 优先让物品贴墙摆放。
   - 候选角度为墙边方向或墙边垂直方向。
   - 因此斜墙上的物品可以输出斜向角度，而不仅限于 `0` 或 `90` 度。
5. 如果纯贴墙候选无法组合出可行解，程序会生成少量室内候选点作为 fallback，仍然优先选择离墙更近的位置。
6. 使用回溯搜索依次摆放物品，并检查以下约束：
   - 物品必须完全在房间轮廓内。
   - 物品不能与门禁区重叠。
   - 物品之间不能发生面积重叠。
   - 冰箱的 `length` 边作为开门边，开门边前方保留一条禁放带，避免其他物品贴住冰箱门。
7. 开启 `--check` 时，程序会对最终输出再次做几何校验，并在结果中输出 `valid: true` 或校验错误。

## 3. 运行环境及运行方式

运行环境：

- Python 3.10+
- Shapely

安装依赖：

```bash
pip install shapely
```

运行命令：

```bash
python3 takehome.py example1.json --check
```

推荐测试命令：

```bash
python3 takehome.py example1.json --check --max-candidates 200
python3 takehome.py example2.json --check --max-candidates 200
python3 takehome.py example3.json --check --max-candidates 200
python3 takehome.py example4.json --check --max-candidates 200
```

可选参数说明：

- `--grid`: 候选点采样步长，默认 `100`。数值越小越精细，但搜索更慢。
- `--max-candidates`: 每个物品保留的候选数量上限，默认 `300`。
- `--check`: 输出前执行几何自检。

## 4. 既定输入的输出示例

以 `example1.json` 为输入：

```bash
python3 takehome.py example1.json --check --max-candidates 200
```

输出示例：
example 1
```json
{
  "feasible": true,
  "placements": {
    "fridge": {
      "center": [
        6456.7357,
        29460.2897
      ],
      "rotation": 90.0
    },
    "iceMaker": {
      "center": [
        6696.7357,
        30490.2897
      ],
      "rotation": 90.0
    },
    "shelf-1": {
      "center": [
        6621.7357,
        31070.2897
      ],
      "rotation": -180.0
    },
    "shelf-2": {
      "center": [
        6621.7357,
        31470.2897
      ],
      "rotation": -180.0
    },
    "shelf-3": {
      "center": [
        5323.4423,
        30441.7939
      ],
      "rotation": -90.0
    },
    "overShelf-1": {
      "center": [
        4923.4423,
        31741.7939
      ],
      "rotation": -164.148
    },
    "overShelf-2": {
      "center": [
        6623.4423,
        32741.7939
      ],
      "rotation": 179.9746
    },
    "overShelf-3": {
      "center": [
        5923.4423,
        32541.7939
      ],
      "rotation": 179.9746
    }
  },
  "candidateCounts": {
    "fridge": 200,
    "iceMaker": 200,
    "shelf-1": 200,
    "shelf-2": 200,
    "shelf-3": 200,
    "overShelf-1": 200,
    "overShelf-2": 200,
    "overShelf-3": 200
  },
  "valid": true
}
```

字段含义：

- `feasible`: 是否找到可行摆放。
- `placements`: 每个物品的中心点坐标和旋转角度。
- `candidateCounts`: 每个物品参与搜索的候选数量，用于观察搜索规模。
- `valid`: 开启 `--check` 后的几何校验结果。
