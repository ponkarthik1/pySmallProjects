import os,time
time_now = time.time()
output_dir = 'images1'
path = os.getcwd()
path = os.path.join(path,output_dir)
if not os.path.exists(path):
    os.mkdir(path)

    
for f in os.listdir(path):
    #list files older than 1 day
    if os.stat(os.path.join(path,f)).st_mtime < time_now - 1 * 86400:
        print (f)
        #os.remove(os.path.join(path, f))
    #print(os.stat(os.path.join(path,f)))
