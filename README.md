# takehome

不规则多边形储物间内的矩形物体摆放求解器。

## 思路

程序把房间轮廓、门禁区、物体和冰箱开门边都建模成几何对象：

- 轮廓使用 `Polygon`
- 门使用禁放区域；内开门额外生成门宽 `N x N` 的开门区域
- 每个物体使用可旋转矩形
- 冰箱开门边前方生成一条窄禁放带，避免其他物体贴住开门边

候选点生成时优先沿所有墙边滑动采样，让物体贴墙摆放；如果墙边组合不可行，再使用少量室内候选点作为 fallback。搜索阶段使用回溯，逐个检查是否越界、挡门、重叠或遮挡冰箱开门边。

## 环境

需要 Python 3 和 Shapely：

```bash
pip install shapely
```

## 运行

```bash
python3 takehome.py example1.json --check
```

可选参数：

```bash
python3 takehome.py example1.json --grid 100 --max-candidates 300 --check
```

- `--grid`: 候选采样步长，单位与输入坐标一致；越小越精细，但越慢
- `--max-candidates`: 每个物体保留的候选数量上限
- `--check`: 输出前对结果做几何自检

## 输出

输出 JSON：

```json
{
  "feasible": true,
  "placements": {
    "fridge": {
      "center": [6456.7357, 29460.2897],
      "rotation": 90.0
    }
  },
  "valid": true
}
```

如果不可行，`feasible` 为 `false`，并给出失败原因和每个物体的候选数量。
