import os

def graph(prompt, negative, width, height, frames, seed, job, image=None):
    def node(kind, **inputs): return {'class_type':kind,'inputs':inputs}
    g={
      '1':node('UNETLoader',unet_name=os.getenv('WAN_UNET','wan2.2_ti2v_5B_fp16.safetensors'),weight_dtype='default'),
      '2':node('CLIPLoader',clip_name=os.getenv('WAN_CLIP','umt5_xxl_fp8_e4m3fn_scaled.safetensors'),type='wan',device='default'),
      '3':node('VAELoader',vae_name=os.getenv('WAN_VAE','wan2.2_vae.safetensors')),
      '4':node('CLIPTextEncode',clip=['2',0],text=prompt),
      '5':node('CLIPTextEncode',clip=['2',0],text=negative),
      '6':node('Wan22ImageToVideoLatent',vae=['3',0],width=width,height=height,length=frames,batch_size=1),
      '7':node('ModelSamplingSD3',model=['1',0],shift=5),
      '8':node('KSampler',model=['7',0],positive=['4',0],negative=['5',0],latent_image=['6',0],seed=seed,steps=30,cfg=5,sampler_name='uni_pc',scheduler='simple',denoise=1),
      '9':node('VAEDecode',samples=['8',0],vae=['3',0]),
      '10':node('CreateVideo',images=['9',0],fps=24),
      '11':node('SaveVideo',video=['10',0],filename_prefix='videoforge/'+job,format='mp4',codec='h264')}
    if image:
        g['12']=node('LoadImage',image=image); g['6']['inputs']['start_image']=['12',0]
    return g
