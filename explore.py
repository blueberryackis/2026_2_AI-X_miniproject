import pandas as pd

df = pd.read_csv("data/walking_network.csv", low_memory=False)

print("데이터 크기")
print(df.shape)

print("\n노드 및 링크 개수")
print(df["NODE_TYPE"].value_counts())

print("\n자치구별 데이터 개수")
print(df["SGG_NM"].value_counts())

print("\n첫 번째 데이터 상세 정보")
print(df.iloc[0].to_string())

print("\n결측치 개수")
print(df.isnull().sum())

nodes = df[df["NODE_TYPE"] == "NODE"].copy()
links = df[df["NODE_TYPE"] == "LINK"].copy()

print("노드 개수:", len(nodes))
print("링크 개수:", len(links))

print("\n노드 예시")
print(nodes.head(1).to_string())

print("\n링크 예시")
print(links.head(1).to_string())