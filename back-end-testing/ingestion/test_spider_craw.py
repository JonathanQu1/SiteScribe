from spider import Spider
API_KEY = "sk-909227fc-d3a0-441e-a58b-37b6ac19812b"

app = Spider(API_KEY)
params = {"limit":5,
    'request': 'chrome'}

url = 'https://docs.aws.amazon.com/'
crawl_result = app.crawl_url(url, params=params)

# Print the formatted crawl result
print("Crawl Results:")
for idx, result in enumerate(crawl_result, 1):
    print(f"\nResult {idx}:")
    print(f"URL: {result.get('url', 'N/A')}")
    print(f"Title: {result.get('title', 'N/A')}")
    print(f"Status Code: {result.get('status_code', 'N/A')}")
    print(f"Content: {result.get('content', 'N/A')}")
    if 'error' in result:
        print(f"Error: {result['error']}")
    print("-" * 50)

# data = [ { 'html': '<html><body><h1>Hello world</h1></body></html>' } ]
# params = {
#     'readability': False,
#     'return_format': 'markdown',
# }
# result = app.transform(data, params=params)
#format crawl_result



links = app.links(url)
print(links)

